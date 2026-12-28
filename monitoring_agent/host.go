package main

import (
	"context"
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
)

type baseline struct {
	at     time.Time
	rx, tx uint64
}

var previous = map[string]baseline{}
var counterLock sync.Mutex
var lastTotal, lastIdle uint64

func rate(d Object, key string, rx, tx uint64) {
	counterLock.Lock()
	defer counterLock.Unlock()
	old, ok := previous[key]
	t := time.Now()
	previous[key] = baseline{t, rx, tx}
	if !ok || old.rx > rx || old.tx > tx {
		return
	}
	secs := t.Sub(old.at).Seconds()
	if secs <= 0 || secs > 45 {
		return
	}
	d["down"] = rx - old.rx
	d["up"] = tx - old.tx
	d["rx"] = float64(rx-old.rx) * 8 / secs / 1e6
	d["tx"] = float64(tx-old.tx) * 8 / secs / 1e6
}

func fileValue(path string) (uint64, error) {
	b, err := os.ReadFile(path)
	if err != nil {
		return 0, err
	}
	return strconv.ParseUint(strings.TrimSpace(string(b)), 10, 64)
}

func deviceRates(d Object, device string) {
	base := filepath.Join("/sys/class/net", device, "statistics")
	rx, e := fileValue(base + "/rx_bytes")
	tx, e2 := fileValue(base + "/tx_bytes")
	if e == nil && e2 == nil {
		rate(d, "dev:"+device, rx, tx)
	}
}

func counters(ctx context.Context) map[string]uint64 {
	stats := map[string]uint64{}
	if cfg.Stats == "" || cfg.Xray == "" {
		return stats
	}
	for _, prefix := range []string{"inbound>>>", "outbound>>>"} {
		// Read only: never request a reset or customer counters.
		b, err := exec.CommandContext(ctx, cfg.Xray, "api", "statsquery", "--server="+cfg.Stats, "-pattern", prefix).Output()
		if err != nil {
			continue
		}
		var reply struct {
			Stat []struct {
				Name  string
				Value json.Number
			}
		}
		if json.Unmarshal(b, &reply) != nil {
			continue
		}
		for _, counter := range reply.Stat {
			// Xray's protobuf JSON omits value for a named counter at zero.
			if counter.Value == "" {
				stats[counter.Name] = 0
				continue
			}
			val, err := strconv.ParseUint(string(counter.Value), 10, 64)
			if err == nil {
				stats[counter.Name] = val
			}
		}
	}
	return stats
}

func rates(d Object, kind string, tags []string, stats map[string]uint64) {
	var down, up uint64
	if len(tags) == 0 {
		return
	}
	for _, tag := range tags {
		p := kind + ">>>" + tag + ">>>traffic>>>"
		a, ok := stats[p+"downlink"]
		b, ok2 := stats[p+"uplink"]
		if !ok || !ok2 {
			return
		}
		down += a
		up += b
	}
	rate(d, kind+":"+strings.Join(tags, ","), down, up)
}

func resources(d Object) {
	if raw, e := os.ReadFile("/proc/stat"); e == nil {
		fields := strings.Fields(strings.SplitN(string(raw), "\n", 2)[0])
		var total, idle uint64
		for i := 1; i < len(fields) && i <= 8; i++ {
			n, _ := strconv.ParseUint(fields[i], 10, 64)
			total += n
			if i == 4 || i == 5 {
				idle += n
			}
		}
		if lastTotal > 0 && total > lastTotal && idle >= lastIdle && idle-lastIdle <= total-lastTotal {
			d["cpu"] = 100 - 100*float64(idle-lastIdle)/float64(total-lastTotal)
		}
		lastTotal, lastIdle = total, idle
	}
	if raw, e := os.ReadFile("/proc/meminfo"); e == nil {
		var total, available uint64
		for _, line := range strings.Split(string(raw), "\n") {
			fmt.Sscanf(line, "MemTotal: %d", &total)
			fmt.Sscanf(line, "MemAvailable: %d", &available)
		}
		if total > 0 && available <= total {
			d["ram"] = 100 - 100*float64(available)/float64(total)
		}
	}
	if raw, e := os.ReadFile("/proc/uptime"); e == nil {
		var uptime float64
		fmt.Sscan(string(raw), &uptime)
		d["uptime"] = int64(uptime)
	}
	var fs syscall.Statfs_t
	if syscall.Statfs("/", &fs) == nil && fs.Blocks > 0 {
		d["disk"] = 100 - 100*float64(fs.Bavail)/float64(fs.Blocks)
	}
}

// A local interface being up says nothing about reachability of the remote peer.
func checkInterfaces(d Object, names []string) {
	if len(names) == 0 {
		return
	}
	devices, err := net.Interfaces()
	if err != nil {
		return
	}
	up := make(map[string]bool, len(devices))
	for _, dev := range devices {
		up[dev.Name] = dev.Flags&net.FlagUp != 0
	}
	for _, name := range names {
		if !up[name] {
			d["interfaces"] = false
			d["state"] = "down"
			d["reason"] = "service"
			return
		}
	}
	d["interfaces"] = true
}

func host(ctx context.Context, stats map[string]uint64) Object {
	d := Object{"state": "ok"}
	resources(d)
	checkInterfaces(d, cfg.Interfaces)
	if len(cfg.Inbounds) > 0 {
		rates(d, "inbound", cfg.Inbounds, stats)
	} else if cfg.Interface != "" {
		deviceRates(d, cfg.Interface)
	}
	if len(cfg.Services)+len(cfg.Listeners) > 0 {
		live := true
		for _, name := range cfg.Services {
			if exec.CommandContext(ctx, "systemctl", "is-active", "--quiet", "--", name).Run() != nil {
				live = false
			}
		}
		for _, address := range cfg.Listeners {
			c, err := (&net.Dialer{Timeout: time.Second}).DialContext(ctx, "tcp", address)
			if err != nil {
				live = false
			} else {
				c.Close()
			}
		}
		d["service"] = live
		if !live {
			d["state"] = "down"
			d["reason"] = "service"
		}
	}
	if cfg.DNS != "" {
		check, cancel := context.WithTimeout(ctx, 2*time.Second)
		_, err := net.DefaultResolver.LookupHost(check, cfg.DNS)
		cancel()
		d["dns"] = err == nil
		if err != nil && d["state"] == "ok" {
			d["state"] = "down"
			d["reason"] = "dns"
		}
	}
	if cfg.ExpectedIP != "" {
		res, err := requestPublic(ctx)
		d["internet"] = err == nil
		if err == nil {
			addr := res.Header.Get("X-Monitor-IP")
			res.Body.Close()
			if net.ParseIP(addr) != nil {
				d["ip"] = addr
			}
			if res.TLS != nil && len(res.TLS.PeerCertificates) > 0 {
				days := int(time.Until(res.TLS.PeerCertificates[0].NotAfter).Hours() / 24)
				if days >= 0 {
					d["tls_days"] = days
				}
			}
			if !net.ParseIP(cfg.ExpectedIP).Equal(net.ParseIP(addr)) {
				d["state"] = "down"
				d["reason"] = "egress"
			}
		} else if d["state"] == "ok" {
			d["state"] = "down"
			d["reason"] = "internet"
		}
	}
	return d
}

func requestPublic(ctx context.Context) (*http.Response, error) {
	r, err := http.NewRequestWithContext(ctx, "GET", cfg.Origin+"/monitoring/v1/check", nil)
	if err != nil {
		return nil, err
	}
	res, err := transport.Do(r)
	if err == nil && res.StatusCode != 204 {
		res.Body.Close()
		return nil, fmt.Errorf("control status %d", res.StatusCode)
	}
	return res, err
}
