package runtimeapp

import (
	"net"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestDisconnectedLargeReplyCannotRetainExecutionLock(t *testing.T) {
	finished := make(chan struct{})
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		defer close(finished)
		writeJSONWithin(w, map[string]string{"result": strings.Repeat("x", 4<<20)}, 100*time.Millisecond)
	}))
	defer server.Close()
	conn, err := net.Dial("tcp", strings.TrimPrefix(server.URL, "http://"))
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	if tcp, ok := conn.(*net.TCPConn); ok {
		_ = tcp.SetReadBuffer(1024)
	}
	if _, err = conn.Write([]byte("GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")); err != nil {
		t.Fatal(err)
	}
	// The client stays connected and stops reading, as observed after abrupt
	// Worker loss. A write timeout must release the handler without client EOF.
	select {
	case <-finished:
	case <-time.After(2 * time.Second):
		conn.Close()
		t.Fatal("large response remained blocked")
	}
}
