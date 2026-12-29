package main

import (
	"context"
	"crypto/tls"
	"encoding/binary"
	"errors"
	"io"
	"net"
	"net/http"
	"net/url"
	"strconv"
	"sync"
	"sync/atomic"
	"time"
)

// Plain VLESS v0, no flow or mux on the private hop. Public transports
// and protocol-specific handshakes remain with the stock Xray processes.
type destination struct {
	udp  bool
	host string
	port int
}

func readTarget(c net.Conn) (destination, error) {
	var d destination
	buf := make([]byte, 5)
	if _, e := io.ReadFull(c, buf); e != nil {
		return d, e
	}
	if buf[0] != 0 || (buf[1] != 1 && buf[1] != 2) {
		return d, errors.New("unsupported command")
	}
	d.udp = buf[1] == 2
	d.port = int(binary.BigEndian.Uint16(buf[2:4]))
	switch buf[4] {
	case 1:
		ip := make(net.IP, 4)
		if _, e := io.ReadFull(c, ip); e != nil {
			return d, e
		}
		d.host = ip.String()
	case 2:
		var n [1]byte
		if _, e := io.ReadFull(c, n[:]); e != nil {
			return d, e
		}
		name := make([]byte, n[0])
		if _, e := io.ReadFull(c, name); e != nil {
			return d, e
		}
		d.host = string(name)
	default:
		return d, errors.New("IPv4 egress only")
	}
	if d.host == "" || d.port == 0 {
		return d, errors.New("invalid destination")
	}
	return d, nil
}

func (d destination) dial(ctx context.Context, device string) (net.Conn, error) {
	// Both name resolution and payload are bound to this exit. A missing
	// interface must never cause a retry on the default route.
	dialer := bound(device)
	dialer.Resolver = &net.Resolver{PreferGo: true, Dial: func(ctx context.Context, network, _ string) (net.Conn, error) {
		return bound(device).DialContext(ctx, network, net.JoinHostPort(cfg.Balancer.Resolver, "53"))
	}}
	network := "tcp4"
	if d.udp {
		network = "udp4"
	}
	return dialer.DialContext(ctx, network, net.JoinHostPort(d.host, strconv.Itoa(d.port)))
}

func forward(dst, src net.Conn, volume *atomic.Uint64, udp, fromClient bool) {
	buf := make([]byte, 32768)
	if udp {
		buf = make([]byte, 65537)
	}
	for {
		var n int
		var e error
		if udp && fromClient {
			if _, e = io.ReadFull(src, buf[:2]); e != nil {
				return
			}
			n, e = io.ReadFull(src, buf[:int(binary.BigEndian.Uint16(buf[:2]))])
		} else if udp {
			n, e = src.Read(buf[2:])
			binary.BigEndian.PutUint16(buf, uint16(n))
			n += 2
		} else {
			n, e = src.Read(buf)
		}
		if n > 0 {
			written, err := dst.Write(buf[:n])
			if err != nil || written != n {
				return
			}
			if udp && !fromClient {
				written -= 2
			}
			if volume != nil {
				volume.Add(uint64(written))
			}
		}
		if e != nil {
			return
		}
	}
}

func (s *selector) handle(c net.Conn) {
	defer c.Close()
	c.SetDeadline(time.Now().Add(10 * time.Second))
	var header [17]byte
	if _, e := io.ReadFull(c, header[:]); e != nil || header[0] != 0 {
		return
	}
	f, ctx := s.begin(sessionKey(header[1:]), c)
	if f == nil {
		return
	}
	defer s.finish(f)
	timeout, stop := context.WithTimeout(ctx, 10*time.Second)
	defer stop()
	path := f.binding.path
	r := path.route
	var dest destination
	var out net.Conn
	var e error
	if r.Interface != "" {
		dest, e = readTarget(c)
		if e == nil {
			out, e = dest.dial(timeout, r.Interface)
		}
	} else {
		out, e = (&net.Dialer{}).DialContext(timeout, "unix", r.Socket+".auto")
	}
	if e != nil {
		return
	}
	defer out.Close()
	s.Lock()
	if !f.binding.flows[f] {
		s.Unlock()
		return
	}
	f.server = out
	s.Unlock()
	out.SetDeadline(time.Now().Add(10 * time.Second))
	if r.Interface == "" {
		// Discard the per-user capability. The local companion uses one
		// service identity per exit and forwards the original TCP/UDP framing.
		id := localID("route:" + r.ID)
		copy(header[1:], id[:])
		if _, e = out.Write(header[:]); e != nil {
			return
		}
	} else if _, e = c.Write([]byte{0, 0}); e != nil {
		return
	}
	c.SetDeadline(time.Time{})
	out.SetDeadline(time.Time{})
	up, down := &path.up, &path.down
	if f.binding.probe {
		up, down = nil, nil
	}
	go func() { forward(out, c, up, dest.udp, true); s.finish(f) }()
	forward(c, out, down, dest.udp, false)
}

func (s *selector) listen(l net.Listener) error {
	for {
		c, e := l.Accept()
		if e != nil {
			return e
		}
		go s.handle(c)
	}
}

// A receiving Master can itself be offline. Verify HTTPS through this
// same path to an independent numeric TLS endpoint before marking it down.
func measure(r Route) Object {
	ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
	var m Object
	if r.Interface != "" {
		m = checkInterface(ctx, r)
	} else {
		m = viaXray(ctx, r)
	}
	cancel()
	if m["state"] == "ok" || m["egress"] == false || r.Interface != "" && m["internet"] == nil {
		return m
	}
	tr := &http.Transport{DisableKeepAlives: true, TLSClientConfig: &tls.Config{MinVersion: tls.VersionTLS12}}
	if r.Interface != "" {
		tr.DialContext = bound(r.Interface).DialContext
	} else {
		tr.Proxy = http.ProxyURL(&url.URL{Scheme: "http", Host: "localhost"})
		tr.DialContext = func(c context.Context, _, _ string) (net.Conn, error) {
			return (&net.Dialer{}).DialContext(c, "unix", r.Socket)
		}
	}
	client := http.Client{Transport: tr, Timeout: 4 * time.Second, CheckRedirect: noRedirect}
	start := time.Now()
	res, e := client.Get("https://" + cfg.Balancer.Health + "/")
	if e == nil {
		res.Body.Close()
		if res.StatusCode >= 200 && res.StatusCode < 400 {
			return Object{"state": "ok", "delay": float64(time.Since(start).Microseconds()) / 1000, "internet": true, "sent": 1, "lost": 0}
		}
	}
	return m
}

func (s *selector) probe() {
	for {
		start := now()
		results := make([]Object, len(s.paths))
		var wg sync.WaitGroup
		for i, p := range s.paths {
			wg.Add(1)
			go func() { defer wg.Done(); results[i] = measure(p.route) }()
		}
		wg.Wait()
		s.Lock()
		for i, p := range s.paths {
			p.update(results[i], start, s.policy)
		}
		s.evict()
		interval := seconds(s.policy.Interval)
		s.Unlock()
		time.Sleep(interval - time.Since(start))
	}
}
