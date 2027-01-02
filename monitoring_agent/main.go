// The optional balancer accepts only authenticated local traffic from Xray.
package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"runtime"
	"sort"
	"sync"
	"time"
)

var version = "1.0.0"
var publicKey string // Injected by the release signer.
const interval = 15 * time.Second

type Object = map[string]any
type Route struct {
	Revision                                               int64
	ID, Purpose, Protocol                                  string
	Interface, Gateway, Peer, Socket, Outbound, ExpectedIP string
	Tunnel                                                 *TunnelProfile
}
type Config struct {
	Balancer                                                                         *BalanceConfig
	Revision                                                                         int64
	Origin, Address, Token, Interface, ReportInterface, Xray, Stats, DNS, ExpectedIP string
	Inbounds, Interfaces, Services, Listeners                                        []string
	Checks                                                                           []Route
}

var cfg Config
var transport *http.Client
var now = time.Now

func noRedirect(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }

func validDevice(name string) bool {
	if len(name) == 0 || len(name) > 15 || name == "." || name == ".." {
		return false
	}
	for i := 0; i < len(name); i++ {
		c := name[i]
		if c < 0x21 || c > 0x7e || c == '/' {
			return false
		}
	}
	return true
}

func configure(filename string) error {
	data, err := os.ReadFile(filename)
	if err != nil {
		return err
	}
	cfg = Config{}
	if err = json.Unmarshal(data, &cfg); err != nil {
		return err
	}
	u, err := url.Parse(cfg.Origin)
	if err != nil || u.Scheme != "https" || u.Hostname() == "" || u.User != nil || u.Path != "" || u.RawQuery != "" || u.Fragment != "" || len(cfg.Token) != 64 || net.ParseIP(cfg.Address) == nil || cfg.Revision <= 0 {
		return errors.New("invalid monitor origin, address or credential")
	}
	if cfg.ReportInterface != "" && !validDevice(cfg.ReportInterface) {
		return errors.New("invalid report interface")
	}
	for _, r := range cfg.Checks {
		if r.Revision <= 0 || r.ID == "" || (r.Purpose != "link" && r.Purpose != "probe") {
			return errors.New("invalid check")
		}
		tunnel := r.Protocol == "wireguard" || r.Protocol == "awg"
		if tunnel && r.Purpose == "probe" {
			if err := validateTunnel(r); err != nil {
				return err
			}
		} else if tunnel {
			if r.Interface == "" || net.ParseIP(r.Gateway).To4() == nil {
				return errors.New("invalid tunnel interface")
			}
		} else if !filepath.IsAbs(r.Socket) {
			return errors.New("missing proxy socket")
		}
	}
	dialer := &net.Dialer{}
	if cfg.ReportInterface != "" {
		dialer = bound(cfg.ReportInterface)
	}
	tr := &http.Transport{DisableCompression: true}
	tr.DialContext = func(ctx context.Context, network, addr string) (net.Conn, error) {
		_, port, err := net.SplitHostPort(addr)
		if err != nil {
			return nil, err
		}
		return dialer.DialContext(ctx, network, net.JoinHostPort(cfg.Address, port))
	}
	transport = &http.Client{Transport: tr, Timeout: 10 * time.Second, CheckRedirect: noRedirect}
	return validateBalancer()
}

func request(ctx context.Context, path string, body []byte) (*http.Response, error) {
	method := "GET"
	if body != nil {
		method = "POST"
	}
	r, err := http.NewRequestWithContext(ctx, method, cfg.Origin+"/monitoring/v1/"+path, bytes.NewReader(body))
	if err != nil {
		return nil, err
	}
	r.Header.Set("Authorization", "Bearer "+cfg.Token)
	r.Header.Set("Content-Type", "application/json")
	return transport.Do(r)
}

func deliver(body []byte) (bool, Manifest) {
	var manifest Manifest
	res, err := request(context.Background(), "report", body)
	if err != nil {
		return false, manifest
	}
	defer res.Body.Close()
	if res.StatusCode != 200 {
		return false, manifest
	}
	_ = json.NewDecoder(io.LimitReader(res.Body, 4096)).Decode(&manifest)
	return true, manifest
}

func atomicWrite(name string, data []byte, mode os.FileMode) error {
	path := name + ".part"
	if err := os.WriteFile(path, data, mode); err != nil {
		return err
	}
	if err := os.Chmod(path, mode); err != nil {
		return err
	}
	return os.Rename(path, name)
}

// Only the newest report may acknowledge a new binary or alter live health.
func drain() {
	files, _ := filepath.Glob("spool/*.json")
	sort.Strings(files)
	if len(files) == 0 {
		return
	}
	for len(files) > 240 {
		os.Remove(files[0])
		files = files[1:]
	}
	deadline := time.Now().Add(8 * time.Second)
	for i := 0; i < len(files) && i < 10; i++ {
		p := files[len(files)-1-i]
		raw, err := os.ReadFile(p)
		if err != nil {
			continue
		}
		var sample struct{ At int64 }
		if json.Unmarshal(raw, &sample) != nil || sample.At < time.Now().Unix()-3600 {
			os.Remove(p)
			continue
		}
		ok, release := deliver(raw)
		if !ok {
			return
		}
		os.Remove(p)
		if i == 0 && sample.At >= time.Now().Unix()-30 {
			if engine != nil && release.Policy != nil {
				engine.apply(*release.Policy)
			}
			if os.Getenv("YVPN_VERIFY_START") == "1" {
				_ = atomicWrite("healthy", []byte(version), 0600)
			}
			if tryUpdate(release) {
				os.Exit(75)
			}
		}
		if time.Now().After(deadline) {
			return
		}
	}
}

var nextChecks = map[string]time.Time{}
var failed = map[string]bool{}

func collect(t time.Time) Object {
	// Ticker delivery can vary by microseconds. Compare the scheduled whole seconds.
	scheduled := t.Round(time.Second)
	checks := Object{}
	var lock sync.Mutex
	var wg sync.WaitGroup
	ctx, cancel := context.WithTimeout(context.Background(), 12*time.Second)
	defer cancel()
	stats := counters(ctx)
	probes := 0
	for _, r := range cfg.Checks {
		if r.Purpose == "probe" {
			probes++
		}
	}
	pos := 0
	lock.Lock()
	for _, route := range cfg.Checks {
		if engine != nil {
			break
		}
		if route.Purpose == "probe" {
			if _, ok := nextChecks[route.ID]; !ok {
				nextChecks[route.ID] = scheduled.Add(time.Duration(pos) * 5 * time.Minute / time.Duration(probes))
			}
			pos++
			if scheduled.Before(nextChecks[route.ID]) {
				continue
			}
		}
		wg.Add(1)
		go func(r Route) {
			defer wg.Done()
			data := checkRoute(ctx, r, stats)
			data["revision"] = r.Revision
			lock.Lock()
			defer lock.Unlock()
			if r.Purpose == "probe" {
				if data["state"] != "ok" && !failed[r.ID] {
					failed[r.ID] = true
					nextChecks[r.ID] = scheduled.Add(30 * time.Second)
					data["state"] = "unknown"
					data["reason"] = "probe"
				} else {
					failed[r.ID] = false
					nextChecks[r.ID] = scheduled.Add(5 * time.Minute)
				}
			}
			checks[r.ID] = data
		}(route)
	}
	lock.Unlock()
	node := host(ctx, stats)
	node["revision"] = cfg.Revision
	wg.Wait()
	report := Object{"at": t.Unix(), "version": version, "node": node, "checks": checks}
	if engine != nil {
		report["balance"] = engine.snapshot(checks)
	}
	return report
}

func main() {
	if len(os.Args) > 1 && os.Args[1] == "version" {
		fmt.Println(version, runtime.GOARCH)
		return
	}
	if len(os.Args) < 2 {
		log.Fatal("configuration file required")
	}
	if len(os.Args) == 3 && os.Args[2] == "validate" {
		if configure(os.Args[1]) != nil {
			log.Fatal("invalid configuration")
		}
		return
	}
	if len(os.Args) == 3 && os.Args[2] == "supervise" {
		supervise(os.Args[1])
		return
	}
	if err := configure(os.Args[1]); err != nil {
		log.Fatal("invalid configuration")
	}
	if err := os.MkdirAll("spool", 0700); err != nil {
		log.Fatal("cannot create queue")
	}
	if cfg.Balancer != nil {
		listener, err := net.Listen("tcp4", fmt.Sprintf("127.0.0.1:%d", cfg.Balancer.Port))
		if err != nil {
			log.Fatal("balancer listener unavailable")
		}
		engine = newSelector(cfg.Checks)
		engine.restore()
		go engine.reconcile()
		go engine.probe()
		go func() { log.Fatal(engine.listen(listener)) }()
	}
	start := now()
	tick := time.NewTicker(interval)
	wake := make(chan bool, 1)
	go func() {
		for range wake {
			drain()
		}
	}()
	for t := start; ; t = <-tick.C {
		sample := collect(t)
		data, err := json.Marshal(sample)
		if err != nil || len(data) > 65536 {
			log.Print("invalid or oversized report")
			continue
		}
		if err = atomicWrite(fmt.Sprintf("spool/%d.json", t.Unix()), data, 0600); err != nil {
			log.Print("cannot save report")
			continue
		}
		select {
		case wake <- true:
		default:
		}
	}
}
