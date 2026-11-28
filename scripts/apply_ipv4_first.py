#!/usr/bin/env python3
"""Apply IPv4-first outbound changes to the current Sudoku source tree.

This script intentionally uses exact, unique source snippets instead of a
line-number-only git patch. It is safe to run more than once.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def replace_once_or_already(relative_path: str, old: str, new: str) -> None:
    path = ROOT / relative_path
    if not path.is_file():
        raise SystemExit(f"ERROR: required source file not found: {relative_path}")

    content = path.read_text(encoding="utf-8")
    old_count = content.count(old)
    new_count = content.count(new)

    if old_count == 1 and new_count == 0:
        path.write_text(content.replace(old, new, 1), encoding="utf-8")
        print(f"PATCHED: {relative_path}")
    elif old_count == 0 and new_count == 1:
        print(f"ALREADY PATCHED: {relative_path}")
    else:
        raise SystemExit(
            f"ERROR: unexpected source layout in {relative_path}: "
            f"old snippet matches={old_count}, new snippet matches={new_count}. "
            "No ambiguous replacement was made. Check the upstream source version."
        )


def create_or_verify(relative_path: str, content: str, marker: str) -> None:
    path = ROOT / relative_path
    if path.exists():
        existing = path.read_text(encoding="utf-8")
        if marker in existing:
            print(f"ALREADY EXISTS: {relative_path}")
            return
        raise SystemExit(
            f"ERROR: {relative_path} already exists but does not contain the expected marker; "
            "refusing to overwrite it."
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    print(f"CREATED: {relative_path}")


helper = r'''package connutil

import (
	"fmt"
	"net"
	"time"
)

// DialTCPPreferIPv4 tries IPv4 addresses first and falls back to IPv6.
// The timeout applies separately to each address-family attempt.
func DialTCPPreferIPv4(address string, timeout time.Duration) (net.Conn, error) {
	d := net.Dialer{Timeout: timeout}

	conn, err4 := d.Dial("tcp4", address)
	if err4 == nil {
		return conn, nil
	}

	conn, err6 := d.Dial("tcp6", address)
	if err6 == nil {
		return conn, nil
	}

	return nil, fmt.Errorf("dial %q failed (IPv4: %v; IPv6: %w)", address, err4, err6)
}

// ResolveUDPAddrPreferIPv4 resolves IPv4 first and falls back to IPv6.
func ResolveUDPAddrPreferIPv4(address string) (*net.UDPAddr, error) {
	addr4, err4 := net.ResolveUDPAddr("udp4", address)
	if err4 == nil {
		return addr4, nil
	}

	addr6, err6 := net.ResolveUDPAddr("udp6", address)
	if err6 == nil {
		return addr6, nil
	}

	return nil, fmt.Errorf("resolve UDP address %q failed (IPv4: %v; IPv6: %w)", address, err4, err6)
}
'''

helper_tests = r'''package connutil

import (
	"net"
	"testing"
	"time"
)

func TestDialTCPPreferIPv4(t *testing.T) {
	listener, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Skipf("IPv4 loopback unavailable: %v", err)
	}
	defer listener.Close()

	conn, err := DialTCPPreferIPv4(listener.Addr().String(), 2*time.Second)
	if err != nil {
		t.Fatalf("DialTCPPreferIPv4: %v", err)
	}
	defer conn.Close()

	local, ok := conn.LocalAddr().(*net.TCPAddr)
	if !ok || local.IP.To4() == nil {
		t.Fatalf("expected IPv4 local address, got %v", conn.LocalAddr())
	}
}

func TestDialTCPPreferIPv6Fallback(t *testing.T) {
	listener, err := net.Listen("tcp6", "[::1]:0")
	if err != nil {
		t.Skipf("IPv6 loopback unavailable: %v", err)
	}
	defer listener.Close()

	conn, err := DialTCPPreferIPv4(listener.Addr().String(), 2*time.Second)
	if err != nil {
		t.Fatalf("IPv6 fallback failed: %v", err)
	}
	defer conn.Close()

	local, ok := conn.LocalAddr().(*net.TCPAddr)
	if !ok || local.IP.To4() != nil {
		t.Fatalf("expected IPv6 local address, got %v", conn.LocalAddr())
	}
}

func TestResolveUDPAddrPreferIPv4(t *testing.T) {
	addr, err := ResolveUDPAddrPreferIPv4("127.0.0.1:53")
	if err != nil {
		t.Fatal(err)
	}
	if addr.IP.To4() == nil {
		t.Fatalf("expected IPv4 address, got %v", addr)
	}
}

func TestResolveUDPAddrPreferIPv6Fallback(t *testing.T) {
	addr, err := ResolveUDPAddrPreferIPv4("[::1]:53")
	if err != nil {
		t.Fatal(err)
	}
	if addr.IP.To4() != nil {
		t.Fatalf("expected IPv6 address, got %v", addr)
	}
}
'''

create_or_verify("pkg/connutil/ipv4.go", helper, "func DialTCPPreferIPv4(")
create_or_verify("pkg/connutil/ipv4_test.go", helper_tests, "func TestDialTCPPreferIPv6Fallback(")

replace_once_or_already(
    "internal/app/server.go",
    '\t\ttarget, err := net.DialTimeout("tcp", destAddrStr, 10*time.Second)',
    '\t\ttarget, err := connutil.DialTCPPreferIPv4(destAddrStr, 10*time.Second)',
)
replace_once_or_already(
    "internal/app/fallback.go",
    '\tdst, err := net.DialTimeout("tcp", cfg.FallbackAddr, fallbackDialTimeout)',
    '\tdst, err := connutil.DialTCPPreferIPv4(cfg.FallbackAddr, fallbackDialTimeout)',
)
replace_once_or_already(
    "internal/tunnel/mux_server.go",
    '\t\treturn net.DialTimeout("tcp", addr, 10*time.Second)',
    '\t\treturn connutil.DialTCPPreferIPv4(addr, 10*time.Second)',
)
replace_once_or_already(
    "internal/tunnel/uot.go",
    '\ta, err := net.ResolveUDPAddr("udp", hostPort)',
    '\ta, err := connutil.ResolveUDPAddrPreferIPv4(hostPort)',
)

print("IPv4-first source changes are ready.")
