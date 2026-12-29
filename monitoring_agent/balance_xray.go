package main

import (
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

// A per-user VLESS hop is confined to loopback. The tag is a fingerprint,
// never the actual hop credential or the user's panel identity.
func localID(value string) sessionKey {
	mac := hmac.New(sha256.New, []byte(cfg.Token))
	mac.Write([]byte(value))
	return sessionKey(mac.Sum(nil)[:16])
}
func (k sessionKey) uuid() string {
	return fmt.Sprintf("%x-%x-%x-%x-%x", k[:4], k[4:6], k[6:8], k[8:10], k[10:])
}

const prefix = "yv-auto-"

func xray(ctx context.Context, action string, reply any, args ...string) error {
	args = append([]string{"api", action, "--server=" + cfg.Stats}, args...)
	out, e := exec.CommandContext(ctx, cfg.Xray, args...).Output()
	if e != nil {
		return e
	}
	if reply != nil {
		return json.Unmarshal(out, reply)
	}
	return nil
}

func (s *selector) authorize(keys map[sessionKey]bool) {
	s.Lock()
	defer s.Unlock()
	s.allowed = keys
	for k, b := range s.keys {
		_, authorized := keys[k]
		if !authorized || len(b.flows) == 0 && now().Sub(b.ended) >= seconds(s.policy.Idle) {
			s.forget(b)
			delete(s.keys, k)
		}
	}
}

// Only reconcile our own ephemeral rules on the dedicated Auto inbound.
// Xray authorizes the public client. The persistent default must be blackhole.
func (s *selector) synchronize(ctx context.Context) error {
	var users struct{ Users []struct{ Email string } }
	var rules struct {
		Rules []struct{ Tag, RuleTag string }
	}
	var outs struct {
		Outbounds []struct {
			Tag           string
			ProxySettings map[string]any
		}
	}
	tag := cfg.Inbounds[0]
	if e := xray(ctx, "inbounduser", &users, "-tag="+tag); e != nil {
		return e
	}
	if e := xray(ctx, "lso", &outs); e != nil {
		return e
	}
	if e := xray(ctx, "lsrules", &rules); e != nil {
		return e
	}
	var blocked bool
	installed, assigned := map[string]bool{}, map[string]bool{}
	for _, o := range outs.Outbounds {
		if o.Tag == "block" && o.ProxySettings["_TypedMessage_"] == "xray.proxy.blackhole.Config" {
			blocked = true
		}
		if strings.HasPrefix(o.Tag, prefix) {
			installed[o.Tag] = true
		}
	}
	if !blocked {
		return errors.New("missing blocking outbound")
	}
	for _, r := range rules.Rules {
		if strings.HasPrefix(r.RuleTag, prefix) {
			assigned[r.RuleTag] = true
		}
	}
	keys := map[sessionKey]bool{}
	var add, route []Object
	for _, u := range users.Users {
		if u.Email == "" || strings.HasPrefix(u.Email, "regexp:") {
			return errors.New("invalid panel identity")
		}
		id := localID(fmt.Sprintf("client:%d:%s:%s", cfg.Balancer.Port, tag, u.Email))
		if _, exists := keys[id]; exists {
			return errors.New("duplicate panel identity")
		}
		// A Master availability probe can connect but is not a subscriber.
		keys[id] = !strings.HasPrefix(strings.ToLower(u.Email), "monitor_")
		sum := sha256.Sum256(id[:])
		name := prefix + hex.EncodeToString(sum[:16])
		if !installed[name] {
			server := Object{"address": "127.0.0.1", "port": cfg.Balancer.Port, "users": []Object{{"id": id.uuid(), "encryption": "none"}}}
			add = append(add, Object{"tag": name, "protocol": "vless", "settings": Object{"vnext": []Object{server}}})
		}
		if !assigned[name] {
			route = append(route, Object{"type": "field", "inboundTag": []string{tag}, "user": []string{u.Email}, "outboundTag": name, "ruleTag": name})
		}
		delete(assigned, name)
		delete(installed, name)
	}
	s.authorize(keys)
	for _, op := range []struct {
		name string
		tags map[string]bool
	}{{"rmrules", assigned}, {"rmo", installed}} {
		for len(op.tags) > 0 {
			var batch []string
			for k := range op.tags {
				batch = append(batch, k)
				delete(op.tags, k)
				if len(batch) == 200 {
					break
				}
			}
			if e := xray(ctx, op.name, nil, batch...); e != nil {
				return e
			}
		}
	}
	if len(add)+len(route) == 0 {
		return nil
	}
	body, e := json.Marshal(Object{"outbounds": add, "routing": Object{"rules": route}})
	if e != nil {
		return e
	}
	// Use a private, unlinked file inherited by the CLI. No identities in argv or logs.
	f, e := os.CreateTemp("", "auto-*")
	if e != nil {
		return e
	}
	defer f.Close()
	if e = os.Remove(f.Name()); e != nil {
		return e
	}
	if _, e = f.Write(body); e != nil {
		return e
	}
	for _, op := range []struct {
		action string
		size   int
	}{{"ado", len(add)}, {"adrules", len(route)}} {
		if op.size == 0 {
			continue
		}
		args := []string{"api", op.action, "--server=" + cfg.Stats, "-timeout=15"}
		if op.action == "adrules" {
			args = append(args, "-append")
		}
		cmd := exec.CommandContext(ctx, cfg.Xray, append(args, "/proc/self/fd/3")...)
		cmd.ExtraFiles = []*os.File{f}
		if e = cmd.Run(); e != nil {
			return fmt.Errorf("%s: %w", op.action, e)
		}
	}
	return nil
}

type BalanceConfig struct {
	Port             int
	Health, Resolver string
}

func (s *selector) reconcile() {
	for {
		ctx, cancel := context.WithTimeout(context.Background(), 25*time.Second)
		e := s.synchronize(ctx)
		cancel()
		s.Lock()
		s.syncOK = e == nil
		s.Unlock()
		time.Sleep(5 * time.Second)
	}
}
func validateBalancer() error {
	b := cfg.Balancer
	if b == nil {
		return nil
	}
	ip, _, e := net.SplitHostPort(cfg.Stats)
	if e != nil || !net.ParseIP(ip).IsLoopback() || len(cfg.Inbounds) != 1 || cfg.Inbounds[0] == "" ||
		b.Port < 1024 || b.Port > 65535 || !filepath.IsAbs(cfg.Xray) || len(cfg.Checks) == 0 ||
		net.ParseIP(b.Resolver).To4() == nil || net.ParseIP(b.Health).To4() == nil || b.Health == cfg.Address {
		return errors.New("invalid balancer")
	}
	for _, r := range cfg.Checks {
		if r.Purpose != "link" || net.ParseIP(r.ExpectedIP).To4() == nil {
			return errors.New("verified IPv4 exit required")
		}
	}
	return nil
}
