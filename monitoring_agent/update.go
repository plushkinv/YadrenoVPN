package main

import (
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"os/exec"
	"regexp"
	"runtime"
	"strings"
	"time"
)

type Artifact struct{ Digest, Signature string }
type Manifest struct {
	Policy  *Policy `json:"policy,omitempty"`
	Version string
	Files   map[string]Artifact
}

var semver = regexp.MustCompile("^[0-9]{1,6}[.][0-9]{1,6}[.][0-9]{1,6}$")

func number(v string) int64 {
	if !semver.MatchString(v) {
		return -1
	}
	var a, b, c int64
	fmt.Sscanf(v, "%d.%d.%d", &a, &b, &c)
	return (a*1000000+b)*1000000 + c
}

func authorized(m Manifest) bool {
	a, ok := m.Files[runtime.GOARCH]
	if !ok || number(m.Version) < 0 || len(a.Digest) != 64 {
		return false
	}
	key, err := hex.DecodeString(publicKey)
	if err != nil || len(key) != ed25519.PublicKeySize {
		return false
	}
	sig, err := hex.DecodeString(a.Signature)
	message := []byte("yadreno-monitor:" + m.Version + ":" + runtime.GOARCH + ":" + a.Digest)
	return err == nil && ed25519.Verify(key, message, sig)
}

func verified(m Manifest, raw []byte) bool {
	return authorized(m) && fmt.Sprintf("%x", sha256.Sum256(raw)) == m.Files[runtime.GOARCH].Digest
}

func pointer(path string) string { b, _ := os.ReadFile(path); return strings.TrimSpace(string(b)) }
func candidate(v string) string {
	if number(v) <= number(version) {
		return ""
	}
	var m Manifest
	path := "monitor-" + v
	meta, e := os.ReadFile(path + ".json")
	if e != nil || json.Unmarshal(meta, &m) != nil || m.Version != v {
		return ""
	}
	b, e := os.ReadFile(path)
	if e != nil || !verified(m, b) {
		return ""
	}
	return "./" + path
}

func requestForDownload(ctx context.Context, target string) (*http.Request, error) {
	r, err := http.NewRequestWithContext(ctx, "GET", target, nil)
	if err == nil {
		r.Header.Set("Authorization", "Bearer "+cfg.Token)
	}
	return r, err
}

func tryUpdate(m Manifest) bool {
	if number(m.Version) <= number(version) || !authorized(m) || pointer("rejected") == m.Version {
		return false
	}
	client := *transport
	client.Timeout = 90 * time.Second
	req, err := requestForDownload(context.Background(), cfg.Origin+"/monitoring/v1/agent/"+runtime.GOARCH)
	if err != nil {
		return false
	}
	res, err := client.Do(req)
	if err != nil {
		return false
	}
	defer res.Body.Close()
	if res.StatusCode != 200 {
		return false
	}
	raw, e := io.ReadAll(io.LimitReader(res.Body, 32<<20))
	if e != nil || !verified(m, raw) {
		log.Print("agent verification failed")
		return false
	}
	meta, _ := json.Marshal(m)
	path := "monitor-" + m.Version
	return atomicWrite(path, raw, 0700) == nil && atomicWrite(path+".json", meta, 0600) == nil &&
		atomicWrite("pending", []byte(m.Version), 0600) == nil
}

// The root-owned original is the trust anchor. Only a signed candidate may be executed.
func supervise(config string) {
	original, err := os.Executable()
	if err != nil {
		log.Fatal(err)
	}
	for {
		path := original
		active := pointer("active")
		if p := candidate(active); p != "" {
			path = p
		}
		pending := pointer("pending")
		testing := false
		if pending != "" {
			if next := candidate(pending); next != "" && number(pending) > number(active) {
				testing = true
				path = next
				os.Remove("healthy")
			} else {
				os.Remove("pending")
			}
		}
		cmd := exec.Command(path, config)
		if testing {
			cmd.Env = append(os.Environ(), "YVPN_VERIFY_START=1")
		}
		cmd.Stdout = os.Stdout
		cmd.Stderr = os.Stderr
		err := cmd.Start()
		if err == nil {
			done := make(chan error, 1)
			go func() { done <- cmd.Wait() }()
			if testing {
				for i := 0; i < 60; i++ {
					if pointer("healthy") == pending {
						if atomicWrite("active", []byte(pending), 0600) == nil {
							os.Remove("pending")
							testing = false
						}
						break
					}
					select {
					case <-done:
						done = nil
						i = 60
					case <-time.After(time.Second):
					}
				}
				if testing && done != nil {
					cmd.Process.Kill()
				}
			}
			if done != nil {
				err = <-done
			}
		}
		if testing {
			log.Print("agent update rejected; returning to previous build")
			_ = atomicWrite("rejected", []byte(pending), 0600)
			os.Remove("pending")
			continue
		}
		if failure, ok := err.(*exec.ExitError); ok && failure.ExitCode() == 75 {
			continue
		}
		log.Fatal("monitor stopped")
	}
}
