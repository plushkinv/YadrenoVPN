package main

import (
	"context"
	"encoding/json"
	"net"
	"os"
	"sort"
	"sync"
	"sync/atomic"
	"time"
)

// The receiver only controls numeric policy. Endpoints and credentials remain local.
type Policy struct {
	Revision int64 `json:"revision"`
	Interval int   `json:"interval"`
	Failures int   `json:"failures"`
	Latency  int   `json:"latency"`
	Window   int   `json:"window"`
	Loss     int   `json:"loss"`
	Recovery int   `json:"recovery"`
	Idle     int   `json:"idle"`
	Top      int   `json:"top"`
}

func (p Policy) valid() bool {
	return p.Revision > 0 && p.Interval >= 5 && p.Interval <= 60 && p.Failures >= 1 && p.Failures <= 20 &&
		p.Latency >= 50 && p.Latency <= 5000 && p.Window >= 60 && p.Window <= 3600 && p.Loss >= 1 && p.Loss <= 100 &&
		p.Recovery >= 10 && p.Recovery <= 3600 && p.Idle >= 60 && p.Idle <= 86400 && p.Top >= 1 && p.Top <= 100
}
func seconds(n int) time.Duration { return time.Duration(n) * time.Second }

type observation struct {
	at    time.Time
	ok    bool
	delay float64
}
type exitPath struct {
	route          Route
	samples        []observation
	offline        string
	failed         int
	slowSince      time.Time
	recovered      time.Time
	ready          bool
	rating, active int
	up, down       atomic.Uint64
	metrics        Object
}
type sessionKey [16]byte
type binding struct {
	path  *exitPath
	ended time.Time
	flows map[*stream]bool
	probe bool
}
type stream struct {
	binding        *binding
	client, server net.Conn
	cancel         context.CancelFunc
}
type change struct {
	From   string `json:"from"`
	To     string `json:"to"`
	Reason string `json:"reason"`
}
type selector struct {
	sync.Mutex
	policy              Policy
	paths               []*exitPath
	keys                map[sessionKey]*binding
	allowed             map[sessionKey]bool
	switches            map[change]int
	syncOK, policyError bool
}

var engine *selector

func newSelector(routes []Route) *selector {
	s := &selector{
		policy: Policy{Interval: 10, Failures: 3, Latency: 500, Window: 300, Loss: 20, Recovery: 180, Idle: 1800, Top: 3},
		keys:   map[sessionKey]*binding{}, switches: map[change]int{},
	}
	for _, r := range routes {
		s.paths = append(s.paths, &exitPath{route: r, metrics: Object{"state": "unknown", "reason": "measurement"}})
	}
	return s
}

func (s *selector) apply(p Policy) {
	s.Lock()
	defer s.Unlock()
	if p.Revision <= s.policy.Revision {
		return
	}
	raw, err := json.Marshal(p)
	if !p.valid() || err != nil || atomicWrite("policy.json", raw, 0600) != nil {
		s.policyError = true
		return
	}
	if p.Latency != s.policy.Latency || p.Interval != s.policy.Interval || p.Window != s.policy.Window {
		for _, path := range s.paths {
			path.slowSince = time.Time{}
			path.samples = nil
		}
	}
	s.policy = p
	s.policyError = false
}
func (s *selector) restore() {
	var p Policy
	if raw, e := os.ReadFile("policy.json"); e == nil && json.Unmarshal(raw, &p) == nil && p.valid() {
		s.policy = p
	}
}

// Prefer the least populated of comparable best routes. Rank changes never move a binding.
func (s *selector) choose() *exitPath {
	choices := make([]*exitPath, 0, len(s.paths))
	for _, p := range s.paths {
		if p.ready {
			choices = append(choices, p)
		}
	}
	if len(choices) == 0 {
		return nil
	}
	sort.SliceStable(choices, func(i, j int) bool {
		a, b := choices[i], choices[j]
		if a.rating == b.rating {
			return a.active < b.active
		}
		return a.rating > b.rating
	})
	best := choices[0]
	for _, p := range choices[:min(len(choices), s.policy.Top)] {
		if p.rating >= choices[0].rating-5 && p.active < best.active {
			best = p
		}
	}
	return best
}

func (s *selector) forget(b *binding) {
	if !b.probe && len(b.flows) > 0 {
		b.path.active--
	}
	for f := range b.flows {
		delete(b.flows, f)
		f.cancel()
		f.client.Close()
		if f.server != nil {
			f.server.Close()
		}
	}
}

// All old sockets, including UDP associations and pending dials, are fenced
// under the same lock used to admit the next flow.
func (s *selector) evict() {
	for k, b := range s.keys {
		if b.path.ready || len(b.flows) == 0 {
			continue
		}
		next := s.choose()
		if next == nil && b.path.offline != "down" && b.path.offline != "egress" {
			continue
		}
		s.forget(b)
		delete(s.keys, k)
		if b.probe {
			continue
		}
		target := ""
		if next != nil {
			target = next.route.ID
			// Reserve until reconnect, so simultaneous failovers spread across exits.
			s.keys[k] = &binding{path: next, ended: now(), flows: map[*stream]bool{}}
			next.active++
		}
		s.switches[change{b.path.route.ID, target, b.path.offline}]++
	}
	// A reservation is not an active user until the first reconnect.
	for _, p := range s.paths {
		p.active = 0
	}
	for _, b := range s.keys {
		if !b.probe && len(b.flows) > 0 {
			b.path.active++
		}
	}
}

func (s *selector) begin(k sessionKey, conn net.Conn) (*stream, context.Context) {
	s.Lock()
	defer s.Unlock()
	customer, authorized := s.allowed[k]
	if !authorized {
		return nil, nil
	}
	b := s.keys[k]
	expired := b != nil && len(b.flows) == 0 && now().Sub(b.ended) >= seconds(s.policy.Idle)
	if b == nil || expired || len(b.flows) == 0 && !b.path.ready {
		path := s.choose()
		if path == nil {
			return nil, nil
		}
		if customer && b != nil && !expired {
			// The transport may have closed before the health check confirmed the outage.
			s.switches[change{b.path.route.ID, path.route.ID, b.path.offline}]++
		}
		b = &binding{path: path, flows: map[*stream]bool{}, probe: !customer}
		s.keys[k] = b
	}
	ctx, cancel := context.WithCancel(context.Background())
	f := &stream{binding: b, client: conn, cancel: cancel}
	if !b.probe && len(b.flows) == 0 {
		b.path.active++
	}
	b.flows[f] = true
	return f, ctx
}
func (s *selector) finish(f *stream) {
	s.Lock()
	defer s.Unlock()
	b := f.binding
	if !b.flows[f] {
		return
	}
	delete(b.flows, f)
	if len(b.flows) == 0 {
		if !b.probe {
			b.path.active--
		}
		b.ended = now()
	}
	f.cancel()
	f.client.Close()
	if f.server != nil {
		f.server.Close()
	}
}

func (p *exitPath) update(m Object, t time.Time, c Policy) {
	p.metrics = m
	ok := m["state"] == "ok"
	delay, _ := m["delay"].(float64)
	p.samples = append(p.samples, observation{t, ok, delay})
	for len(p.samples) > 1 && t.Sub(p.samples[0].at) > seconds(c.Window) {
		p.samples = p.samples[1:]
	}
	if ok {
		p.failed = 0
		if delay <= float64(c.Latency) {
			p.slowSince = time.Time{}
		} else if p.slowSince.IsZero() {
			p.slowSince = t
		}
	} else {
		p.failed++
	}
	lost := 0
	total := 0.0
	for _, v := range p.samples {
		if !v.ok {
			lost++
			continue
		}
		total += v.delay
	}
	n := len(p.samples)
	p.rating = max(0, 100-100*lost/n-int(total/float64(max(1, n-lost))/10))
	full := n*c.Interval >= c.Window
	cause := ""
	switch {
	case m["egress"] == false:
		cause = "egress"
	case p.failed >= c.Failures:
		cause = "down"
	case full && lost*100 > n*c.Loss:
		cause = "loss"
	case !p.slowSince.IsZero() && t.Sub(p.slowSince) >= seconds(c.Window):
		cause = "latency"
	}
	if cause != "" && (p.offline == "" || cause == "down" || cause == "egress") {
		p.offline = cause
		p.ready = false
		p.recovered = time.Time{}
	}
	if p.offline != "" {
		if !ok || delay > float64(c.Latency) {
			p.recovered = time.Time{}
			return
		}
		if p.recovered.IsZero() {
			p.recovered = t
		}
		if t.Sub(p.recovered) < seconds(c.Recovery) {
			return
		}
		p.samples = p.samples[n-1:]
		p.rating = max(0, 100-int(delay/10))
		p.offline = ""
	}
	if ok {
		p.ready = true
	}
}

func (s *selector) snapshot(checks Object) Object {
	s.Lock()
	defer s.Unlock()
	routes := Object{}
	for _, p := range s.paths {
		m := Object{"revision": p.route.Revision}
		for k, v := range p.metrics {
			m[k] = v
		}
		up, down := p.up.Swap(0), p.down.Swap(0)
		m["up"], m["down"] = up, down
		m["tx"], m["rx"] = float64(up)*8/interval.Seconds()/1e6, float64(down)*8/interval.Seconds()/1e6
		checks[p.route.ID] = m
		routes[p.route.ID] = Object{"active": p.active, "bytes": up + down, "score": p.rating, "ready": p.ready}
	}
	changes := []Object{}
	for c, n := range s.switches {
		changes = append(changes, Object{"from": c.From, "to": c.To, "reason": c.Reason, "count": n})
	}
	clear(s.switches)
	return Object{"applied": s.policy.Revision, "error": s.policyError, "sync": s.syncOK, "routes": routes, "switches": changes}
}
