package taskapi

import (
	"bytes"
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"mime"
	"net/http"
	"net/url"
	"reflect"
	"regexp"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"
)

const sessionCookie = "finrun_session"
const csrfCookie = "finrun_csrf"
const maxBody = 4096
const maxArtifactBytes = 32 << 20

var idPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$`)
var digestPattern = regexp.MustCompile(`^[0-9a-f]{64}$`)
var codePattern = regexp.MustCompile(`^[0-9]{6}$`)
var codeInputPattern = regexp.MustCompile(`^(?:(SH|SZ))?([0-9]{6})(?:\.(SH|SZ))?$`)
var secretPattern = regexp.MustCompile(`^[A-Za-z0-9_-]{32,128}$`)

type server struct {
	cfg      Config
	store    Store
	sessions SessionRepository
}

// New 校验本机会话和来源配置；返回的处理器不暴露内部 runtime/attempt API。
func New(cfg Config, store Store, sessions SessionRepository) (http.Handler, error) {
	if store == nil || sessions == nil {
		return nil, errors.New("task API requires a store and sessions")
	}
	origin, err := url.Parse(cfg.AllowedOrigin)
	if err != nil || origin.Host == "" || origin.User != nil || origin.RawQuery != "" || origin.Fragment != "" || origin.Path != "" || origin.Scheme != "http" && origin.Scheme != "https" {
		return nil, errors.New("task API requires an exact http(s) origin without path")
	}
	if origin.Scheme == "https" && !cfg.SecureCookies {
		return nil, errors.New("https origin requires secure cookies")
	}
	if !cfg.SecureCookies && origin.Hostname() != "127.0.0.1" && origin.Hostname() != "localhost" && origin.Hostname() != "::1" {
		return nil, errors.New("insecure session cookies are restricted to local origins")
	}
	if cfg.SessionTTL == 0 {
		cfg.SessionTTL = 24 * time.Hour
	}
	if cfg.SessionTTL <= 0 || cfg.SessionTTL > 24*time.Hour {
		return nil, errors.New("session TTL must be positive and at most 24 hours")
	}
	if cfg.Now == nil {
		cfg.Now = time.Now
	}
	s := &server{cfg: cfg, store: store, sessions: sessions}
	mux := http.NewServeMux()
	s.historyRoutes(mux)
	mux.HandleFunc("GET /v1/me", s.me)
	mux.HandleFunc("GET /v1/storage", s.auth(s.storage, false))
	if cfg.HistoryPrimary {
		s.primaryRoutes(mux)
	} else {
		mux.HandleFunc("POST /v1/runs", s.auth(s.submit, true))
		mux.HandleFunc("GET /v1/runs", s.auth(s.list, false))
		mux.HandleFunc("GET /v1/runs/{id}", s.auth(s.get, false))
		mux.HandleFunc("GET /v1/runs/{id}/events", s.auth(s.events, false))
		mux.HandleFunc("GET /v1/runs/{id}/artifacts/{digest}", s.auth(s.artifact, false))
		mux.HandleFunc("POST /v1/runs/{id}/{action}", s.auth(s.control, true))
		mux.HandleFunc("POST /v1/runs/{id}/retry", s.auth(s.retry, true))
		mux.HandleFunc("GET /v1/runs/{id}/checkpoint", s.auth(s.checkpoint, false))
		mux.HandleFunc("GET /v1/runs/{id}/report", s.auth(s.report, false))
		mux.HandleFunc("POST /v1/monitors", s.auth(s.createMonitor, true))
		mux.HandleFunc("GET /v1/monitors", s.auth(s.listMonitors, false))
		mux.HandleFunc("GET /v1/monitors/{id}", s.auth(s.getMonitor, false))
		mux.HandleFunc("GET /v1/monitors/{id}/events", s.auth(s.monitorEvents, false))
		mux.HandleFunc("POST /v1/monitors/{id}/check", s.auth(s.mutateMonitor, true))
		mux.HandleFunc("PATCH /v1/monitors/{id}", s.auth(s.mutateMonitor, true))
		mux.HandleFunc("DELETE /v1/monitors/{id}", s.auth(s.mutateMonitor, true))
	}
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Referrer-Policy", "no-referrer")
		// Bind requests to the configured authority. This also protects local
		// deployments against a DNS-rebinding origin reaching the server.
		if !strings.EqualFold(r.Host, origin.Host) {
			fail(w, http.StatusForbidden, "origin_rejected")
			return
		}
		mux.ServeHTTP(w, r)
	}), nil
}

func hash(value string) string {
	sum := sha256.Sum256([]byte(value))
	return hex.EncodeToString(sum[:])
}

func randomToken() (string, error) {
	var raw [32]byte
	if _, err := rand.Read(raw[:]); err != nil {
		return "", err
	}
	return base64.RawURLEncoding.EncodeToString(raw[:]), nil
}

func writeJSON(w http.ResponseWriter, status int, body any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(body)
}

func fail(w http.ResponseWriter, status int, code string) {
	writeJSON(w, status, map[string]string{"error": code})
}

func (s *server) sameOrigin(r *http.Request) bool {
	values := r.Header.Values("Origin")
	return len(values) == 1 && values[0] == s.cfg.AllowedOrigin
}

func (s *server) setCookies(w http.ResponseWriter, raw, csrf string, expiry time.Time) {
	// Use the injected clock for deterministic tests and integer rounding.
	maxAge := int(expiry.Sub(s.cfg.Now()).Seconds())
	if maxAge < 1 {
		maxAge = 1
	}
	for _, c := range []*http.Cookie{
		{Name: sessionCookie, Value: raw, HttpOnly: true},
		{Name: csrfCookie, Value: csrf, HttpOnly: false},
	} {
		c.Path = "/"
		c.Secure = s.cfg.SecureCookies
		c.SameSite = http.SameSiteStrictMode
		c.Expires = expiry
		c.MaxAge = maxAge
		http.SetCookie(w, c)
	}
}

func (s *server) validSession(r *http.Request) (Session, bool, error) {
	raw, err := uniqueCookie(r, sessionCookie)
	if err != nil || !secretPattern.MatchString(raw) {
		return Session{}, false, nil
	}
	sess, err := s.sessions.Get(r.Context(), hash(raw))
	if errors.Is(err, ErrNotFound) {
		return Session{}, false, nil
	}
	if err != nil {
		return Session{}, false, err
	}
	if !sess.ExpiresAt.After(s.cfg.Now()) || sess.TokenHash != hash(raw) || sess.OwnerID != "local-a" || !digestPattern.MatchString(sess.CSRFHash) {
		return Session{}, false, nil
	}
	return sess, true, nil
}

func (s *server) createSession(w http.ResponseWriter, r *http.Request) (Session, error) {
	raw, err := randomToken()
	if err != nil {
		return Session{}, err
	}
	csrf, err := randomToken()
	if err != nil {
		return Session{}, err
	}
	sess := Session{TokenHash: hash(raw), OwnerID: "local-a", CSRFHash: hash(csrf), ExpiresAt: s.cfg.Now().UTC().Add(s.cfg.SessionTTL)}
	if err = s.sessions.Save(r.Context(), sess); err != nil {
		return Session{}, err
	}
	// 替换过期或旧身份的 Cookie，不暴露其原始值。
	if previous, cookieErr := uniqueCookie(r, sessionCookie); cookieErr == nil && secretPattern.MatchString(previous) {
		if err = s.sessions.Delete(r.Context(), hash(previous)); err != nil {
			_ = s.sessions.Delete(r.Context(), sess.TokenHash)
			return Session{}, err
		}
	}
	s.setCookies(w, raw, csrf, sess.ExpiresAt)
	return sess, nil
}

func uniqueCookie(r *http.Request, name string) (string, error) {
	value := ""
	count := 0
	for _, c := range r.Cookies() {
		if c.Name == name {
			value = c.Value
			count++
		}
	}
	if count != 1 {
		return "", errors.New("missing or ambiguous cookie")
	}
	return value, nil
}

type authenticated func(http.ResponseWriter, *http.Request, Session)

func (s *server) auth(next authenticated, mutating bool) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		sess, valid, err := s.validSession(r)
		if err != nil {
			fail(w, 503, "session_unavailable")
			return
		}
		if !valid {
			fail(w, 401, "authentication_required")
			return
		}
		if mutating {
			csrf, cookieErr := uniqueCookie(r, csrfCookie)
			values := r.Header.Values("X-CSRF-Token")
			if !s.sameOrigin(r) || cookieErr != nil || len(values) != 1 || !secretPattern.MatchString(csrf) || subtle.ConstantTimeCompare([]byte(csrf), []byte(values[0])) != 1 || subtle.ConstantTimeCompare([]byte(hash(values[0])), []byte(sess.CSRFHash)) != 1 {
				fail(w, 403, "csrf_rejected")
				return
			}
		}
		next(w, r, sess)
	}
}

func (s *server) me(w http.ResponseWriter, r *http.Request) {
	sess, valid, err := s.validSession(r)
	if err != nil {
		fail(w, 503, "session_unavailable")
		return
	}
	if valid {
		csrf, cookieErr := uniqueCookie(r, csrfCookie)
		if cookieErr != nil || !secretPattern.MatchString(csrf) || subtle.ConstantTimeCompare([]byte(hash(csrf)), []byte(sess.CSRFHash)) != 1 {
			valid = false
		}
	}
	if !valid {
		sess, err = s.createSession(w, r)
		if err != nil {
			fail(w, 503, "session_unavailable")
			return
		}
	}
	writeJSON(w, 200, map[string]any{"user_id": sess.OwnerID, "expires_at": sess.ExpiresAt})
}

func storeError(w http.ResponseWriter, err error) {
	switch {
	case errors.Is(err, ErrNotFound):
		fail(w, 404, "not_found")
	case errors.Is(err, ErrConflict):
		fail(w, 409, "idempotency_conflict")
	case errors.Is(err, ErrQueueFull):
		fail(w, 429, "queue_full")
	case errors.Is(err, ErrInvalidInput):
		fail(w, 400, "invalid_input")
	default:
		fail(w, 503, "store_unavailable")
	}
}

func (s *server) submit(w http.ResponseWriter, r *http.Request, sess Session) {
	var in SubmitInput
	if err := decode(r, &in); err != nil {
		fail(w, 400, "invalid_json")
		return
	}
	matched := codeInputPattern.FindStringSubmatch(strings.ToUpper(strings.TrimSpace(in.Code)))
	if matched == nil || matched[1] != "" && matched[3] != "" && matched[1] != matched[3] {
		fail(w, 400, "invalid_input")
		return
	}
	in.Code, in.ExchangeHint = matched[2], matched[1]
	if in.ExchangeHint == "" {
		in.ExchangeHint = matched[3]
	}
	if !codePattern.MatchString(in.Code) || in.SourceMode != "online" && in.SourceMode != "sample" || !idPattern.MatchString(in.RequestKey) || in.SourceMode == "sample" && (in.Code != "000000" || in.ExchangeHint != "") {
		fail(w, 400, "invalid_input")
		return
	}
	run, replay, err := s.store.Submit(r.Context(), sess.OwnerID, in)
	if err != nil {
		storeError(w, err)
		return
	}
	status := http.StatusAccepted
	if replay {
		status = http.StatusOK
	}
	w.Header().Set("Location", "/v1/runs/"+run.ID)
	writeJSON(w, status, map[string]any{"run": run, "replayed": replay})
}

func pagination(r *http.Request, allowed ...string) (int, error) {
	q, err := url.ParseQuery(r.URL.RawQuery)
	if err != nil {
		return 0, ErrInvalidInput
	}
	for key, values := range q {
		valid := false
		for _, candidate := range allowed {
			if key == candidate {
				valid = true
			}
		}
		if !valid || len(values) != 1 {
			return 0, ErrInvalidInput
		}
	}
	limit := 50
	if text, exists := q["limit"]; exists {
		limit, err = strconv.Atoi(text[0])
		if err != nil || limit < 1 || limit > 100 {
			return 0, ErrInvalidInput
		}
	}
	return limit, nil
}

func (s *server) list(w http.ResponseWriter, r *http.Request, sess Session) {
	limit, err := pagination(r, "limit", "before")
	if err != nil || r.URL.Query().Get("before") != "" {
		fail(w, 400, "invalid_pagination")
		return
	}
	runs, err := s.store.List(r.Context(), sess.OwnerID, limit, "")
	if err != nil {
		storeError(w, err)
		return
	}
	if runs == nil {
		runs = []Run{}
	}
	writeJSON(w, 200, map[string]any{"runs": runs})
}

func pathID(w http.ResponseWriter, r *http.Request) (string, bool) {
	id := r.PathValue("id")
	if !idPattern.MatchString(id) {
		fail(w, 404, "not_found")
		return "", false
	}
	return id, true
}

func (s *server) get(w http.ResponseWriter, r *http.Request, sess Session) {
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	run, err := s.store.Get(r.Context(), sess.OwnerID, id)
	if err != nil {
		storeError(w, err)
		return
	}
	writeJSON(w, 200, map[string]any{"run": run})
}

func (s *server) events(w http.ResponseWriter, r *http.Request, sess Session) {
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	limit, err := pagination(r, "limit", "after")
	if err != nil {
		fail(w, 400, "invalid_pagination")
		return
	}
	var after int64
	if text := r.URL.Query().Get("after"); text != "" {
		after, err = strconv.ParseInt(text, 10, 64)
		if err != nil || after < 0 {
			fail(w, 400, "invalid_pagination")
			return
		}
	}
	// Explicitly check ownership even when a run has zero events. A repository
	// returning an empty list for a hidden run cannot reveal its existence.
	if _, err = s.store.Get(r.Context(), sess.OwnerID, id); err != nil {
		storeError(w, err)
		return
	}
	events, err := s.store.Events(r.Context(), sess.OwnerID, id, after, limit)
	if err != nil {
		storeError(w, err)
		return
	}
	if events == nil {
		events = []Event{}
	}
	writeJSON(w, 200, map[string]any{"events": events})
}

func (s *server) artifact(w http.ResponseWriter, r *http.Request, sess Session) {
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	digest := r.PathValue("digest")
	if !digestPattern.MatchString(digest) {
		fail(w, 404, "not_found")
		return
	}
	if _, err := s.store.Get(r.Context(), sess.OwnerID, id); err != nil {
		storeError(w, err)
		return
	}
	a, err := s.store.Artifact(r.Context(), sess.OwnerID, id, digest)
	if err != nil {
		storeError(w, err)
		return
	}
	if len(a.Data) > maxArtifactBytes || hash(string(a.Data)) != digest {
		fail(w, 503, "artifact_unavailable")
		return
	}
	// Sources are downloadable inert bytes. Never serve source-provided HTML or
	// arbitrary MIME types in the same origin as the authenticated API.
	contentType := "application/octet-stream"
	if a.ContentType == "application/json" {
		contentType = "application/json"
	}
	w.Header().Set("Content-Type", contentType)
	w.Header().Set("Content-Security-Policy", "default-src 'none'; sandbox")
	w.Header().Set("Content-Disposition", `attachment; filename="`+digest+`.json"`)
	w.Header().Set("Content-Length", strconv.Itoa(len(a.Data)))
	w.WriteHeader(200)
	_, _ = w.Write(a.Data)
}

// decode enforces one UTF-8 JSON value, a size bound, exact fields and unique
// keys at every nesting level; encoding/json by itself permits duplicate keys.
func decode(r *http.Request, dst any) error {
	typeName, _, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
	if err != nil || typeName != "application/json" {
		return ErrInvalidInput
	}
	raw, err := io.ReadAll(io.LimitReader(r.Body, maxBody+1))
	if err != nil || len(raw) > maxBody || !utf8.Valid(raw) {
		return ErrInvalidInput
	}
	check := json.NewDecoder(bytes.NewReader(raw))
	check.UseNumber()
	if err = uniqueJSON(check, 0); err != nil {
		return err
	}
	if _, err = check.Token(); !errors.Is(err, io.EOF) {
		return ErrInvalidInput
	}
	// DisallowUnknownFields accepts case-insensitive field spellings. Public
	// request keys are exact protocol identifiers, so reject those aliases too.
	var fields map[string]json.RawMessage
	if err = json.Unmarshal(raw, &fields); err != nil || fields == nil {
		return ErrInvalidInput
	}
	allowed := map[string]bool{}
	shape := reflect.TypeOf(dst).Elem()
	for i := 0; i < shape.NumField(); i++ {
		name := strings.Split(shape.Field(i).Tag.Get("json"), ",")[0]
		if name != "-" {
			allowed[name] = true
		}
	}
	for key := range fields {
		if !allowed[key] {
			return ErrInvalidInput
		}
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	return dec.Decode(dst)
}

func uniqueJSON(dec *json.Decoder, depth int) error {
	if depth > 16 {
		return ErrInvalidInput
	}
	token, err := dec.Token()
	if err != nil {
		return ErrInvalidInput
	}
	delim, isDelim := token.(json.Delim)
	if !isDelim {
		return nil
	}
	switch delim {
	case '{':
		keys := map[string]bool{}
		for dec.More() {
			key, err := dec.Token()
			name, ok := key.(string)
			if err != nil || !ok || keys[name] {
				return ErrInvalidInput
			}
			keys[name] = true
			if err = uniqueJSON(dec, depth+1); err != nil {
				return err
			}
		}
		end, err := dec.Token()
		if err != nil || end != json.Delim('}') {
			return ErrInvalidInput
		}
	case '[':
		for dec.More() {
			if err = uniqueJSON(dec, depth+1); err != nil {
				return err
			}
		}
		end, err := dec.Token()
		if err != nil || end != json.Delim(']') {
			return ErrInvalidInput
		}
	default:
		return ErrInvalidInput
	}
	return nil
}
