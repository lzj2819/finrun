package runtimeapp

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"

	"finrun/internal/taskstore"
)

// The local model gateway keeps the real provider key inside the runtime
// process. Workers receive a per-attempt token instead; the token is valid
// only while that attempt is the active execution, so a compromised worker
// can neither read the key nor use the gateway after its attempt settles.
// The gateway relays request bytes untouched, enforces the pinned model name
// and body limits, and never logs prompts or responses.
const (
	gatewayRequestLimit  = 512 * 1024
	gatewayResponseLimit = 2 * 1024 * 1024
	deepSeekCompletions  = "https://api.deepseek.com/chat/completions"
)

// gatewayUpstreamURL is a variable only so tests can stub the provider.
var gatewayUpstreamURL = deepSeekCompletions

type modelGatewaySession struct {
	attemptID string
	runID     string
	model     string
}

var gatewayHTTPClient = &http.Client{Timeout: 180 * time.Second}

// gatewayURL derives the worker-visible gateway endpoint from the worker
// callback origin unless an explicit URL is configured.
func (r *Runtime) gatewayURL() string {
	if r.cfg.ModelGatewayURL != "" {
		return r.cfg.ModelGatewayURL
	}
	origin, err := url.Parse(r.cfg.WorkerURL)
	if err != nil || origin.Host == "" {
		return ""
	}
	return origin.Scheme + "://" + origin.Host + "/internal/v1/model"
}

func (r *Runtime) issueModelToken(a taskstore.Attempt) string {
	raw := make([]byte, 32)
	if _, err := rand.Read(raw); err != nil {
		return ""
	}
	token := hex.EncodeToString(raw)
	r.mu.Lock()
	if r.modelTokens == nil {
		r.modelTokens = map[string]modelGatewaySession{}
	}
	r.modelTokens[token] = modelGatewaySession{attemptID: a.ID, runID: a.RunID, model: r.cfg.ModelName}
	r.mu.Unlock()
	return token
}

func (r *Runtime) revokeModelToken(token string) {
	if token == "" {
		return
	}
	r.mu.Lock()
	delete(r.modelTokens, token)
	r.mu.Unlock()
}

// modelBootstrapCredential returns what the worker sees as its model
// credential: the real key (default mode) or a gateway token.
func (r *Runtime) modelBootstrapCredential(a taskstore.Attempt) (key, gatewayURL string) {
	if !r.cfg.ModelGatewayEnabled || r.cfg.ModelKey == "" {
		return r.cfg.ModelKey, ""
	}
	token := r.issueModelToken(a)
	if token == "" {
		return r.cfg.ModelKey, ""
	}
	return token, r.gatewayURL()
}

func (r *Runtime) serveModelGateway(w http.ResponseWriter, q *http.Request) {
	token := strings.TrimPrefix(q.Header.Get("Authorization"), "Bearer ")
	r.mu.Lock()
	session, ok := r.modelTokens[token]
	active := r.active
	r.mu.Unlock()
	if !ok || active == nil || active.a.ID != session.attemptID {
		http.Error(w, "MODEL_GATEWAY_UNAUTHORIZED", http.StatusUnauthorized)
		return
	}
	body, err := io.ReadAll(io.LimitReader(q.Body, gatewayRequestLimit+1))
	if err != nil || len(body) > gatewayRequestLimit || len(body) == 0 {
		http.Error(w, "MODEL_GATEWAY_REQUEST_LIMIT", http.StatusRequestEntityTooLarge)
		return
	}
	var probe struct {
		Model string `json:"model"`
	}
	if json.Unmarshal(body, &probe) != nil || probe.Model != session.model {
		http.Error(w, "MODEL_GATEWAY_MODEL_PINNED", http.StatusForbidden)
		return
	}
	upstream, err := http.NewRequest(http.MethodPost, gatewayUpstreamURL, bytes.NewReader(body))
	if err != nil {
		http.Error(w, "MODEL_GATEWAY_INTERNAL", http.StatusInternalServerError)
		return
	}
	upstream.Header.Set("Content-Type", "application/json")
	upstream.Header.Set("Authorization", "Bearer "+r.cfg.ModelKey)
	response, err := gatewayHTTPClient.Do(upstream)
	if err != nil {
		http.Error(w, "MODEL_GATEWAY_UPSTREAM_UNAVAILABLE", http.StatusBadGateway)
		return
	}
	defer response.Body.Close()
	reply, err := io.ReadAll(io.LimitReader(response.Body, gatewayResponseLimit+1))
	if err != nil || len(reply) > gatewayResponseLimit {
		http.Error(w, "MODEL_GATEWAY_RESPONSE_LIMIT", http.StatusBadGateway)
		return
	}
	contentType := response.Header.Get("Content-Type")
	if contentType == "" {
		contentType = "application/json"
	}
	w.Header().Set("Content-Type", contentType)
	w.WriteHeader(response.StatusCode)
	_, _ = w.Write(reply)
}
