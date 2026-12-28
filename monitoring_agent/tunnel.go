package main

import (
	"context"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"net/netip"
	"strconv"
	"strings"

	"github.com/amnezia-vpn/amneziawg-go/v3/conn"
	"github.com/amnezia-vpn/amneziawg-go/v3/device"
	"github.com/amnezia-vpn/amneziawg-go/v3/tun/netstack"
)

// Client probes use a short-lived network stack with exactly one peer and one control destination.
type TunnelProfile struct {
	Address, Endpoint, PrivateKey, PublicKey, PresharedKey string
	MTU                                                    int
	Options                                                map[string]string
}

func (p *TunnelProfile) settings(protocol string, dest netip.Addr) (string, error) {
	var b strings.Builder
	invalid := errors.New("invalid tunnel profile")
	key := func(name, value string) bool {
		raw, err := base64.StdEncoding.DecodeString(value)
		if err != nil || len(raw) != 32 || string(raw) == string(make([]byte, 32)) {
			return false
		}
		b.WriteString(name + "=" + hex.EncodeToString(raw) + "\n")
		return true
	}
	if !key("private_key", p.PrivateKey) {
		return "", invalid
	}
	for k, v := range p.Options {
		if protocol != "awg" || strings.ContainsAny(v, "\n\r\x00") || v == "" {
			return "", invalid
		}
		switch k {
		case "jc", "jmin", "jmax", "s1", "s2", "s3", "s4", "h1", "h2", "h3", "h4", "i1", "i2", "i3", "i4", "i5", "random_trailers", "header_protection_key", "content_padding_addition":
			b.WriteString(k + "=" + v + "\n")
		default:
			return "", invalid
		}
	}
	if !key("public_key", p.PublicKey) || (p.PresharedKey != "" && !key("preshared_key", p.PresharedKey)) {
		return "", invalid
	}
	endpoint, err := netip.ParseAddrPort(p.Endpoint)
	if err != nil || endpoint.Port() == 0 {
		return "", invalid
	}
	b.WriteString("endpoint=" + endpoint.String() + "\nallowed_ip=" + dest.String() + "/" + strconv.Itoa(dest.BitLen()) + "\n")
	return b.String(), nil
}

func clientDevice(r Route) (*device.Device, *netstack.Net, error) {
	p := r.Tunnel
	if p == nil {
		return nil, nil, errors.New("missing tunnel profile")
	}
	local, err := netip.ParseAddr(p.Address)
	target := netip.MustParseAddr(cfg.Address)
	if err != nil || local.BitLen() != target.BitLen() || local == target || local.Zone() != "" {
		return nil, nil, errors.New("invalid tunnel address")
	}
	mtu := p.MTU
	if mtu == 0 {
		mtu = 1280
	}
	if mtu < 576 || mtu > 65535 {
		return nil, nil, errors.New("invalid MTU")
	}
	settings, err := p.settings(r.Protocol, target)
	if err != nil {
		return nil, nil, err
	}
	tun, stack, err := netstack.CreateNetTUN([]netip.Addr{local}, nil, mtu)
	if err != nil {
		return nil, nil, err
	}
	dev := device.NewDevice(tun, conn.NewDefaultBind(), device.NewLogger(device.LogLevelSilent, ""))
	if err = dev.IpcSet(settings); err != nil {
		dev.Close()
		return nil, nil, err
	}
	return dev, stack, nil
}

func validateTunnel(r Route) error {
	dev, _, err := clientDevice(r)
	if err == nil {
		dev.Close()
	}
	return err
}

func viaTunnel(ctx context.Context, r Route) Object {
	unknown := Object{"state": "unknown", "reason": "measurement"}
	dev, stack, err := clientDevice(r)
	if err != nil {
		return unknown
	}
	defer dev.Close()
	if err = dev.Up(); err != nil {
		return unknown
	}
	d := control(ctx, r, pinned(stack.DialContext), "tunnel")
	status, err := dev.IpcGet()
	if err == nil {
		for _, line := range strings.Split(status, "\n") {
			if s, ok := strings.CutPrefix(line, "last_handshake_time_sec="); ok {
				epoch, _ := strconv.ParseInt(s, 10, 64)
				d["tunnel"] = epoch > 0
				if epoch > 0 {
					d["handshake"] = epoch
					if d["reason"] == "tunnel" {
						d["reason"] = "internet"
					}
				}
			}
		}
	}
	return d
}
