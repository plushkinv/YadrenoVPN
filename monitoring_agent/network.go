package main

import (
	"context"
	"crypto/tls"
	"encoding/binary"
	"math"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
)

// Local check-only Xray HTTP inbounds listen on Unix sockets. This client has no direct fallback.
func viaXray(ctx context.Context, r Route) Object {
	unknown := Object{"state": "unknown", "reason": "measurement"}
	if !filepath.IsAbs(r.Socket) {
		return unknown
	}
	// A companion process can be active shortly before it binds its socket.
	for i := 0; ; i++ {
		if _, err := os.Stat(r.Socket); err == nil {
			break
		}
		if i >= 10 || ctx.Err() != nil {
			return unknown
		}
		time.Sleep(100 * time.Millisecond)
	}
	tr := &http.Transport{Proxy: http.ProxyURL(&url.URL{Scheme: "http", Host: "localhost"}), DisableKeepAlives: true}
	var connected atomic.Bool
	tr.DialContext = func(c context.Context, _, _ string) (net.Conn, error) {
		conn, err := (&net.Dialer{}).DialContext(c, "unix", r.Socket)
		if err == nil {
			connected.Store(true)
		}
		return conn, err
	}
	d := control(ctx, r, tr, "outbound")
	if !connected.Load() {
		return unknown
	}
	return d
}

// The transport must already be confined to the requested path. Never send the enrolment token here.
func control(ctx context.Context, r Route, tr *http.Transport, reason string) Object {
	d := Object{"state": "down", "reason": reason, "sent": 1, "lost": 1, "internet": false}
	client := http.Client{Transport: tr, Timeout: 9 * time.Second, CheckRedirect: noRedirect}
	req, err := http.NewRequestWithContext(ctx, "GET", cfg.Origin+"/monitoring/v1/check", nil)
	if err != nil {
		return d
	}
	if tr.Proxy != nil {
		// Pin the CONNECT destination while retaining the public Host and TLS name.
		tr.TLSClientConfig = &tls.Config{ServerName: req.URL.Hostname()}
		port := req.URL.Port()
		if port == "" {
			port = "443"
		}
		req.URL.Host = net.JoinHostPort(cfg.Address, port)
	}
	begin := time.Now()
	res, err := client.Do(req)
	if err != nil {
		return d
	}
	res.Body.Close()
	if res.StatusCode != 204 {
		return d
	}
	d["internet"] = true
	d["delay"] = float64(time.Since(begin).Microseconds()) / 1000
	addr := net.ParseIP(res.Header.Get("X-Monitor-IP"))
	if addr == nil {
		d["state"] = "unknown"
		d["reason"] = "measurement"
		return d
	}
	d["ip"] = addr.String()
	d["lost"] = 0
	if r.ExpectedIP != "" {
		match := net.ParseIP(r.ExpectedIP).Equal(addr)
		d["egress"] = match
		if !match {
			d["reason"] = "egress"
			return d
		}
	}
	d["state"] = "ok"
	delete(d, "reason")
	return d
}

func pinned(dial func(context.Context, string, string) (net.Conn, error)) *http.Transport {
	return &http.Transport{DisableKeepAlives: true, DialContext: func(c context.Context, network, addr string) (net.Conn, error) {
		_, port, err := net.SplitHostPort(addr)
		if err != nil {
			return nil, err
		}
		return dial(c, network, net.JoinHostPort(cfg.Address, port))
	}}
}

func checkRoute(ctx context.Context, r Route, stats map[string]uint64) Object {
	if r.Tunnel != nil {
		return viaTunnel(ctx, r)
	}
	if r.Interface != "" {
		return checkInterface(ctx, r)
	}
	d := viaXray(ctx, r)
	if r.Outbound != "" {
		rates(d, "outbound", []string{r.Outbound}, stats)
	}
	return d
}

// Select the actual peer by longest allowed prefix, including on shared devices.
func peerFor(output string, addr string) string {
	ip, err := netip.ParseAddr(addr)
	if err != nil {
		return ""
	}
	best, peer := -1, ""
	for _, line := range strings.Split(output, "\n") {
		fields := strings.Fields(strings.ReplaceAll(line, ",", " "))
		if len(fields) < 2 {
			continue
		}
		for _, raw := range fields[1:] {
			p, err := netip.ParsePrefix(raw)
			if err == nil && p.Contains(ip) && p.Bits() > best {
				best, peer = p.Bits(), fields[0]
			}
		}
	}
	return peer
}

func peerCounters(ctx context.Context, tool string, r Route, peer string, d Object) {
	for _, field := range []string{"latest-handshakes", "transfer"} {
		raw, err := exec.CommandContext(ctx, tool, "show", r.Interface, field).Output()
		if err != nil {
			continue
		}
		for _, line := range strings.Split(string(raw), "\n") {
			fields := strings.Fields(line)
			if len(fields) < 2 || fields[0] != peer {
				continue
			}
			a, err := strconv.ParseUint(fields[1], 10, 64)
			if err != nil {
				continue
			}
			if field == "latest-handshakes" && a > 0 {
				d["handshake"] = a
			}
			if field == "transfer" && len(fields) == 3 {
				b, err := strconv.ParseUint(fields[2], 10, 64)
				if err == nil {
					rate(d, "peer:"+r.ID, a, b)
				}
			}
		}
	}
}

func checkInterface(ctx context.Context, r Route) Object {
	tool := "awg"
	if r.Protocol == "wireguard" {
		tool = "wg"
	}
	if _, err := net.InterfaceByName(r.Interface); err != nil {
		return Object{"state": "down", "reason": "tunnel", "tunnel": false}
	}
	raw, err := exec.CommandContext(ctx, tool, "show", r.Interface, "allowed-ips").Output()
	peer := peerFor(string(raw), r.Gateway)
	if r.Peer != "" && peer != r.Peer || err == nil && peer == "" {
		return Object{"state": "unknown", "reason": "measurement"}
	}
	// With no readable peer table only a dedicated interface may be configured.
	proven := peer == "" || peerFor(string(raw), cfg.Address) == peer
	result := make(chan Object, 1)
	if proven {
		go func() { result <- control(ctx, r, pinned(bound(r.Interface).DialContext), "internet") }()
	}
	data := echo(ctx, r.Interface, r.Gateway)
	if data["state"] != "unknown" {
		data["tunnel"] = data["state"] == "ok"
	}
	if peer != "" {
		peerCounters(ctx, tool, r, peer, data)
	} else {
		deviceRates(data, r.Interface)
	}
	if !proven {
		if data["state"] != "down" {
			data["state"] = "unknown"
			data["reason"] = "measurement"
		}
		return data
	}
	internet := <-result
	for _, k := range []string{"internet", "egress", "ip"} {
		if value, ok := internet[k]; ok {
			data[k] = value
		}
	}
	if internet["internet"] == true {
		if cfg.Balancer != nil {
			// Compare the same end-to-end delay for tunnel and proxy candidates.
			data["delay"] = internet["delay"]
		}
		// HTTPS through the selected peer proves reachability even when echo replies are filtered.
		if data["state"] != "ok" {
			// A filtered gateway cannot supply a packet-loss estimate.
			delete(data, "sent")
			delete(data, "lost")
		}
		data["tunnel"] = true
		data["state"] = internet["state"]
		delete(data, "reason")
		if v, ok := internet["reason"]; ok {
			data["reason"] = v
		}
	} else if data["state"] != "down" {
		data["state"] = internet["state"]
		data["reason"] = internet["reason"]
	}
	return data
}

func checksum(p []byte) uint16 {
	var n uint32
	for i := 0; i+1 < len(p); i += 2 {
		n += uint32(binary.BigEndian.Uint16(p[i:]))
	}
	for n > 65535 {
		n = (n >> 16) + (n & 65535)
	}
	return ^uint16(n)
}

func bound(device string) *net.Dialer {
	return &net.Dialer{Control: func(_, _ string, c syscall.RawConn) error {
		var problem error
		if err := c.Control(func(fd uintptr) {
			problem = syscall.SetsockoptString(int(fd), syscall.SOL_SOCKET, syscall.SO_BINDTODEVICE, device)
		}); err != nil {
			return err
		}
		return problem
	}}
}

func echo(ctx context.Context, device, gateway string) Object {
	d := Object{"state": "unknown", "reason": "measurement"}
	ip := net.ParseIP(gateway).To4()
	if ip == nil {
		return d
	}
	if _, err := net.InterfaceByName(device); err != nil {
		return Object{"state": "down", "reason": "tunnel"}
	}
	socket, err := bound(device).DialContext(ctx, "ip4:icmp", gateway)
	if err != nil {
		if strings.Contains(err.Error(), "unreachable") {
			return Object{"state": "down", "reason": "tunnel"}
		}
		return d
	}
	defer socket.Close()
	const count = 5
	packet := make([]byte, 24)
	packet[0] = 8
	binary.BigEndian.PutUint16(packet[4:], uint16(os.Getpid()))
	binary.BigEndian.PutUint64(packet[8:], uint64(time.Now().UnixNano()))
	buf := make([]byte, 1500)
	received := 0
	var total, jitter, prev float64
	for i := 0; i < count; i++ {
		if ctx.Err() != nil {
			return d
		}
		binary.BigEndian.PutUint16(packet[2:], 0)
		binary.BigEndian.PutUint16(packet[6:], uint16(i))
		binary.BigEndian.PutUint16(packet[2:], checksum(packet))
		start := time.Now()
		socket.SetDeadline(start.Add(1200 * time.Millisecond))
		if _, err := socket.Write(packet); err != nil {
			continue
		}
		for {
			n, from, err := socket.(*net.IPConn).ReadFromIP(buf)
			if err != nil {
				break
			}
			if !from.IP.Equal(ip) || n != len(packet) || buf[0] != 0 || string(buf[4:n]) != string(packet[4:]) {
				continue
			}
			ms := float64(time.Since(start).Microseconds()) / 1000
			if received > 0 {
				jitter += math.Abs(ms - prev)
			}
			total += ms
			prev = ms
			received++
			break
		}
		time.Sleep(100 * time.Millisecond)
	}
	d["sent"] = count
	d["lost"] = count - received
	if received == 0 {
		d["state"] = "down"
		d["reason"] = "tunnel"
		return d
	}
	d["state"] = "ok"
	delete(d, "reason")
	d["delay"] = total / float64(received)
	if received > 1 {
		d["jitter"] = jitter / float64(received-1)
	}
	return d
}
