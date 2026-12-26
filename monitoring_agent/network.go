package main

import (
	"context"
	"encoding/binary"
	"fmt"
	"math"
	"net"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
)

// Local check-only Xray HTTP inbounds listen on Unix sockets. This client has no direct fallback.
func viaXray(ctx context.Context, r Route) Object {
	d := Object{"state": "down", "reason": "outbound", "sent": 1, "lost": 1}
	if !filepath.IsAbs(r.Socket) {
		d["state"] = "unknown"
		d["reason"] = "measurement"
		return d
	}
	// A companion process can be active shortly before it binds its socket.
	for i := 0; ; i++ {
		if _, err := os.Stat(r.Socket); err == nil {
			break
		}
		if i >= 10 || ctx.Err() != nil {
			return Object{"state": "unknown", "reason": "measurement"}
		}
		time.Sleep(100 * time.Millisecond)
	}
	tr := &http.Transport{Proxy: http.ProxyURL(&url.URL{Scheme: "http", Host: "localhost"}), DisableKeepAlives: true}
	tr.DialContext = func(c context.Context, _, _ string) (net.Conn, error) {
		return (&net.Dialer{}).DialContext(c, "unix", r.Socket)
	}
	client := http.Client{Transport: tr, Timeout: 9 * time.Second, CheckRedirect: noRedirect}
	req, err := http.NewRequestWithContext(ctx, "GET", cfg.Origin+"/monitoring/v1/check", nil)
	if err != nil {
		return d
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
	d["delay"] = float64(time.Since(begin).Microseconds()) / 1000
	addr := res.Header.Get("X-Monitor-IP")
	if net.ParseIP(addr) != nil {
		d["ip"] = addr
	}
	if r.ExpectedIP != "" && !net.ParseIP(r.ExpectedIP).Equal(net.ParseIP(addr)) {
		d["reason"] = "egress"
		return d
	}
	d["state"] = "ok"
	d["lost"] = 0
	delete(d, "reason")
	return d
}

func checkLink(ctx context.Context, l Route, stats map[string]uint64) Object {
	if l.Interface == "" {
		data := viaXray(ctx, l)
		rates(data, "outbound", []string{l.Outbound}, stats)
		return data
	}
	data := echo(ctx, l.Interface, l.Gateway)
	deviceRates(data, l.Interface)
	if output, err := exec.CommandContext(ctx, "awg", "show", l.Interface, "latest-handshakes").Output(); err == nil {
		fields := strings.Fields(string(output))
		var epoch int64
		if len(fields) == 2 {
			fmt.Sscan(fields[1], &epoch)
			if epoch > 0 {
				data["handshake"] = epoch
			}
		}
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

func echo(ctx context.Context, device, gateway string) Object {
	d := Object{"state": "unknown", "reason": "measurement"}
	ip := net.ParseIP(gateway).To4()
	if ip == nil {
		return d
	}
	if _, err := net.InterfaceByName(device); err != nil {
		return Object{"state": "down", "reason": "tunnel"}
	}
	dial := net.Dialer{Control: func(_, _ string, c syscall.RawConn) error {
		var problem error
		if err := c.Control(func(fd uintptr) {
			problem = syscall.SetsockoptString(int(fd), syscall.SOL_SOCKET, syscall.SO_BINDTODEVICE, device)
		}); err != nil {
			return err
		}
		return problem
	}}
	socket, err := dial.DialContext(ctx, "ip4:icmp", gateway)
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
