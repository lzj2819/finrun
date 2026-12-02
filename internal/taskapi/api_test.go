package taskapi

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

const origin = "http://127.0.0.1:8080"

type memSessions struct {
	mu   sync.Mutex
	rows map[string]Session
	err  error
}

func (m *memSessions) Save(_ context.Context, s Session) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.err != nil {
		return m.err
	}
	m.rows[s.TokenHash] = s
	return nil
}
func (m *memSessions) Get(_ context.Context, key string) (Session, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.err != nil {
		return Session{}, m.err
	}
	s, ok := m.rows[key]
	if !ok {
		return Session{}, ErrNotFound
	}
	return s, nil
}
func (m *memSessions) Delete(_ context.Context, key string) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.err != nil {
		return m.err
	}
	delete(m.rows, key)
	return nil
}

type fakeStore struct {
	owners         map[string]string
	runs           map[string]Run
	submissions    []SubmitInput
	submitOwners   []string
	submitErr      error
	replay         bool
	artifactDigest string
	artifactData   []byte
}

func newFakeStore() *fakeStore {
	data := []byte(`{"immutable":true}`)
	return &fakeStore{owners: map[string]string{"run-a": "local-a", "run-b": "local-b"}, runs: map[string]Run{"run-a": {ID: "run-a", Code: "000000", SourceMode: "sample", Status: "queued"}, "run-b": {ID: "run-b", Code: "600519", SourceMode: "online", Status: "queued"}}, artifactDigest: hash(string(data)), artifactData: data}
}
func (f *fakeStore) Submit(_ context.Context, owner string, in SubmitInput) (Run, bool, error) {
	f.submissions = append(f.submissions, in)
	f.submitOwners = append(f.submitOwners, owner)
	if f.submitErr != nil {
		return Run{}, false, f.submitErr
	}
	return f.runs["run-a"], f.replay, nil
}
func (f *fakeStore) List(_ context.Context, owner string, limit int, before string) ([]Run, error) {
	var runs []Run
	for id, o := range f.owners {
		if owner == o {
			runs = append(runs, f.runs[id])
		}
	}
	return runs, nil
}
func (f *fakeStore) Get(_ context.Context, owner, id string) (Run, error) {
	if f.owners[id] != owner {
		return Run{}, ErrNotFound
	}
	return f.runs[id], nil
}
func (f *fakeStore) Events(ctx context.Context, owner, id string, after int64, limit int) ([]Event, error) {
	if _, err := f.Get(ctx, owner, id); err != nil {
		return nil, err
	}
	if after >= 1 {
		return nil, nil
	}
	return []Event{{Seq: 1, Kind: "queued", Payload: json.RawMessage(`{}`)}}, nil
}
func (f *fakeStore) Artifact(ctx context.Context, owner, id, digest string) (Artifact, error) {
	if _, err := f.Get(ctx, owner, id); err != nil {
		return Artifact{}, err
	}
	if id != "run-a" || digest != f.artifactDigest {
		return Artifact{}, ErrNotFound
	}
	return Artifact{ContentType: "application/json", Data: f.artifactData}, nil
}

type apiFixture struct {
	handler  http.Handler
	cfg      Config
	store    *fakeStore
	sessions *memSessions
	now      time.Time
}

func fixture(t *testing.T) *apiFixture {
	t.Helper()
	f := &apiFixture{store: newFakeStore(), sessions: &memSessions{rows: map[string]Session{}}, now: time.Date(2026, 10, 15, 1, 0, 0, 0, time.UTC)}
	f.cfg = Config{AllowedOrigin: origin, Now: func() time.Time { return f.now }}
	var err error
	f.handler, err = New(f.cfg, f.store, f.sessions)
	if err != nil {
		t.Fatal(err)
	}
	return f
}
func req(t *testing.T, h http.Handler, method, path, body string, cookies []*http.Cookie, csrf, requestOrigin string) *httptest.ResponseRecorder {
	t.Helper()
	r := httptest.NewRequest(method, origin+path, strings.NewReader(body))
	r.Header.Set("Content-Type", "application/json")
	if requestOrigin != "" {
		r.Header.Set("Origin", requestOrigin)
	}
	if csrf != "" {
		r.Header.Set("X-CSRF-Token", csrf)
	}
	for _, c := range cookies {
		r.AddCookie(c)
	}
	w := httptest.NewRecorder()
	h.ServeHTTP(w, r)
	return w
}
func localSession(t *testing.T, f *apiFixture) ([]*http.Cookie, string) {
	t.Helper()
	w := req(t, f.handler, "GET", "/v1/me", "", nil, "", "")
	if w.Code != 200 {
		t.Fatalf("automatic session status=%d body=%s", w.Code, w.Body.String())
	}
	var csrf string
	for _, cookie := range w.Result().Cookies() {
		if cookie.Name == csrfCookie {
			csrf = cookie.Value
		}
	}
	if csrf == "" {
		t.Fatal("automatic session did not set a CSRF cookie")
	}
	return w.Result().Cookies(), csrf
}

func TestAutomaticSessionPersistsOnlyHashesAndCookiePolicy(t *testing.T) {
	f := fixture(t)
	w := req(t, f.handler, "GET", "/v1/me", "", nil, "", "")
	if w.Code != 200 {
		t.Fatal(w.Code, w.Body.String())
	}
	cookies := w.Result().Cookies()
	if len(cookies) != 2 {
		t.Fatalf("cookies=%d", len(cookies))
	}
	var raw, csrf string
	for _, c := range cookies {
		if c.Path != "/" || c.SameSite != http.SameSiteStrictMode || c.Secure || c.MaxAge != 86400 {
			t.Fatalf("cookie policy differs: %s", c.Name)
		}
		switch c.Name {
		case sessionCookie:
			if !c.HttpOnly {
				t.Fatal("session cookie must be HttpOnly")
			}
			raw = c.Value
		case csrfCookie:
			if c.HttpOnly {
				t.Fatal("CSRF cookie must be readable by local UI")
			}
			csrf = c.Value
		}
	}
	if !secretPattern.MatchString(raw) || !secretPattern.MatchString(csrf) {
		t.Fatal("missing random tokens")
	}
	sess, ok := f.sessions.rows[hash(raw)]
	if !ok || sess.TokenHash == raw || sess.CSRFHash == csrf || sess.CSRFHash != hash(csrf) || sess.OwnerID != "local-a" {
		t.Fatal("session repository must contain hashes only")
	}
	for _, secret := range []string{raw, sess.TokenHash, sess.CSRFHash} {
		if strings.Contains(w.Body.String(), secret) {
			t.Fatal("secret authentication material leaked")
		}
	}
	if w.Header().Get("Cache-Control") != "no-store" {
		t.Fatal("login must not be cached")
	}
}

func TestLocalIdentityCannotReadOtherOwnersObjects(t *testing.T) {
	f := fixture(t)
	a, _ := localSession(t, f)
	w := req(t, f.handler, "GET", "/v1/runs", "", a, "", "")
	if w.Code != 200 || !strings.Contains(w.Body.String(), "run-a") || strings.Contains(w.Body.String(), "run-b") {
		t.Fatalf("owner-scoped list failed: %s", w.Body.String())
	}
	for _, suffix := range []string{"", "/events", "/artifacts/" + f.store.artifactDigest} {
		hidden := req(t, f.handler, "GET", "/v1/runs/run-b"+suffix, "", a, "", "")
		missing := req(t, f.handler, "GET", "/v1/runs/missing"+suffix, "", a, "", "")
		if hidden.Code != 404 || hidden.Code != missing.Code || hidden.Body.String() != missing.Body.String() {
			t.Fatalf("hidden object differs from absent object: %d %s", hidden.Code, hidden.Body.String())
		}
	}
	if w = req(t, f.handler, "GET", "/v1/runs/run-a", "", a, "", ""); w.Code != 200 {
		t.Fatal("own run unavailable")
	}
	if w = req(t, f.handler, "GET", "/v1/runs/run-a/events", "", a, "", ""); w.Code != 200 {
		t.Fatal("own events unavailable")
	}
	// A knows a valid digest but cannot fetch it through a different owned run.
	f.store.owners["another-a"] = "local-a"
	f.store.runs["another-a"] = Run{ID: "another-a"}
	if w := req(t, f.handler, "GET", "/v1/runs/another-a/artifacts/"+f.store.artifactDigest, "", a, "", ""); w.Code != 404 {
		t.Fatal("digest alone bypassed run registration")
	}
	w = req(t, f.handler, "GET", "/v1/runs/run-a/artifacts/"+f.store.artifactDigest, "", a, "", "")
	if w.Code != 200 || w.Body.String() != string(f.store.artifactData) || !strings.HasPrefix(w.Header().Get("Content-Disposition"), "attachment;") {
		t.Fatal("registered immutable artifact unavailable")
	}
}

func TestMutationsRequireOriginAndSessionBoundCSRF(t *testing.T) {
	f := fixture(t)
	a, csrfA := localSession(t, f)
	csrfB := strings.Repeat("x", 43)
	body := `{"code":"000000","source_mode":"sample","request_key":"request.1"}`
	for _, test := range []struct {
		name, origin, csrf string
		cookies            []*http.Cookie
	}{
		{"missing-origin", "", csrfA, a}, {"foreign-origin", "https://evil.test", csrfA, a}, {"missing-csrf", origin, "", a}, {"foreign-csrf", origin, csrfB, a}, {"missing-cookie", origin, csrfA, a[:1]},
	} {
		t.Run(test.name, func(t *testing.T) {
			w := req(t, f.handler, "POST", "/v1/runs", body, test.cookies, test.csrf, test.origin)
			if w.Code != 403 {
				t.Fatal(w.Code, w.Body.String())
			}
		})
	}
	if len(f.store.submissions) != 0 {
		t.Fatal("rejected mutation reached repository")
	}
	w := req(t, f.handler, "POST", "/v1/runs", body, a, csrfA, origin)
	if w.Code != 202 || len(f.store.submissions) != 1 || f.store.submitOwners[0] != "local-a" {
		t.Fatal("valid authenticated submit failed")
	}
}

func TestInvalidSubmissionDoesNotCreateTasks(t *testing.T) {
	f := fixture(t)
	cookies, csrf := localSession(t, f)
	for _, body := range []string{
		`{"code":"519","source_mode":"online","request_key":"r"}`,
		`{"code":"000000","source_mode":"sample","request_key":"r","owner_id":"local-b"}`,
		`{"code":"000000","source_mode":"sample","request_key":"r","owner":"local-b"}`,
		`{"code":"000000","source_mode":"sample","request_key":"r","code":"600519"}`,
		`{"code":"600519","source_mode":"sample","request_key":"r"}`,
		`{"code":600519,"source_mode":"online","request_key":"r"}`,
		`{"code":"000001","source_mode":"fallback","request_key":"r"}`,
		`{"code":"000001","source_mode":"online","request_key":"../r"}`,
		`{"CODE":"000001","source_mode":"online","request_key":"r"}`,
		`{"code":"000001","source_mode":"online","request_key":"r"} {}`,
		`null`, `[]`, `{"code":"` + strings.Repeat("1", 5000) + `"}`, string([]byte{'{', '"', 'a', '"', ':', '"', 0xff, '"', '}'}),
	} {
		w := req(t, f.handler, "POST", "/v1/runs", body, cookies, csrf, origin)
		if w.Code != 400 {
			t.Fatalf("invalid submit was accepted: status=%d body=%s", w.Code, body)
		}
	}
	if len(f.store.submissions) != 0 {
		t.Fatal("invalid input created a task")
	}
	valid := `{"code":"000001","source_mode":"online","request_key":"r"}`
	w := req(t, f.handler, "POST", "/v1/runs", valid, cookies, csrf, origin)
	if w.Code != 202 || f.store.submissions[0].Code != "000001" {
		t.Fatal("leading-zero stock code was lost")
	}
}

func TestIdempotencyAndQueueErrorsAreExplicit(t *testing.T) {
	f := fixture(t)
	cookies, csrf := localSession(t, f)
	body := `{"code":"000000","source_mode":"sample","request_key":"r"}`
	f.store.replay = true
	if w := req(t, f.handler, "POST", "/v1/runs", body, cookies, csrf, origin); w.Code != 200 || !strings.Contains(w.Body.String(), `"replayed":true`) {
		t.Fatal("replayed submission status differs")
	}
	for _, test := range []struct {
		err    error
		status int
		code   string
	}{{ErrConflict, 409, "idempotency_conflict"}, {ErrQueueFull, 429, "queue_full"}, {errors.New("secret database path"), 503, "store_unavailable"}} {
		f.store.submitErr = test.err
		w := req(t, f.handler, "POST", "/v1/runs", body, cookies, csrf, origin)
		if w.Code != test.status || !strings.Contains(w.Body.String(), test.code) || strings.Contains(w.Body.String(), "secret database path") {
			t.Fatal("store error mapping leaked details or wrong status")
		}
	}
}

func TestStockCodeNormalizationPreservesExchangeHint(t *testing.T) {
	f := fixture(t)
	cookies, csrf := localSession(t, f)
	for _, sample := range []struct{ raw, code, hint string }{
		{"SH600519", "600519", "SH"}, {"600519.SH", "600519", "SH"},
		{" sz000858 ", "000858", "SZ"}, {"SZ000858.SZ", "000858", "SZ"},
		{"SZ600519", "600519", "SZ"}, // source must compare this hint with actual identity
		{"600519", "600519", ""},
	} {
		body, _ := json.Marshal(map[string]string{"code": sample.raw, "source_mode": "online", "request_key": "normalize"})
		w := req(t, f.handler, "POST", "/v1/runs", string(body), cookies, csrf, origin)
		if w.Code != 202 {
			t.Fatalf("valid code syntax rejected: %s status=%d", sample.raw, w.Code)
		}
		in := f.store.submissions[len(f.store.submissions)-1]
		if in.Code != sample.code || in.ExchangeHint != sample.hint {
			t.Fatal("code/hint normalization lost input meaning")
		}
	}
	before := len(f.store.submissions)
	for _, code := range []string{"SH600519.SZ", "SZ000858.SH", "HK600519", "600519.SH.SZ", "60051", "6005190"} {
		body, _ := json.Marshal(map[string]string{"code": code, "source_mode": "online", "request_key": "reject"})
		if w := req(t, f.handler, "POST", "/v1/runs", string(body), cookies, csrf, origin); w.Code != 400 {
			t.Fatal("invalid code or conflicting exchange hints accepted")
		}
	}
	for _, body := range []string{`{"code":"600519","source_mode":"online","request_key":"reject","exchange_hint":"SH"}`, `{"code":"600519","source_mode":"online","request_key":"reject","-":"SH"}`} {
		if w := req(t, f.handler, "POST", "/v1/runs", body, cookies, csrf, origin); w.Code != 400 {
			t.Fatal("hidden Go field accepted as HTTP body input")
		}
	}
	if len(f.store.submissions) != before {
		t.Fatal("invalid exchange format created a task")
	}
}

func TestAutomaticSessionSurvivesHandlerRestartAndRotatesExpiry(t *testing.T) {
	f := fixture(t)
	cookies, _ := localSession(t, f)
	var err error
	f.handler, err = New(f.cfg, f.store, f.sessions)
	if err != nil {
		t.Fatal(err)
	}
	if w := req(t, f.handler, "GET", "/v1/me", "", cookies, "", ""); w.Code != 200 || !strings.Contains(w.Body.String(), "local-a") {
		t.Fatal("session lost across handler recreation")
	}
	f.now = f.now.Add(24 * time.Hour)
	rotated := req(t, f.handler, "GET", "/v1/me", "", cookies, "", "")
	if rotated.Code != 200 || len(rotated.Result().Cookies()) != 2 {
		t.Fatal("expired session was not automatically replaced")
	}
	if old := req(t, f.handler, "GET", "/v1/runs", "", cookies, "", ""); old.Code != 401 {
		t.Fatal("expired session remains valid")
	}
	if current := req(t, f.handler, "GET", "/v1/runs", "", rotated.Result().Cookies(), "", ""); current.Code != 200 {
		t.Fatal("replacement session is unavailable")
	}
}

func TestAutomaticSessionReplacesLegacyIdentityAndRejectsAmbiguousCookies(t *testing.T) {
	f := fixture(t)
	cookies, _ := localSession(t, f)
	for _, cookie := range cookies {
		if cookie.Name == sessionCookie {
			sess := f.sessions.rows[hash(cookie.Value)]
			sess.OwnerID = "local-b"
			f.sessions.rows[hash(cookie.Value)] = sess
		}
	}
	w := req(t, f.handler, "GET", "/v1/me", "", cookies, "", "")
	if w.Code != 200 || !strings.Contains(w.Body.String(), "local-a") {
		t.Fatal("legacy identity was not replaced")
	}
	if old := req(t, f.handler, "GET", "/v1/runs", "", cookies, "", ""); old.Code != 401 {
		t.Fatal("legacy identity session survived rotation")
	}
	newCookies := w.Result().Cookies()
	if me := req(t, f.handler, "GET", "/v1/me", "", newCookies, "", ""); me.Code != 200 || !strings.Contains(me.Body.String(), "local-a") {
		t.Fatal("rotated session has wrong owner")
	}
	ambiguous := append(newCookies, &http.Cookie{Name: sessionCookie, Value: strings.Repeat("x", 43)})
	if w = req(t, f.handler, "GET", "/v1/runs", "", ambiguous, "", ""); w.Code != 401 {
		t.Fatal("ambiguous session cookie accepted")
	}
}

func TestAutomaticSessionRepairsMissingCSRF(t *testing.T) {
	f := fixture(t)
	cookies, _ := localSession(t, f)
	var sessionOnly []*http.Cookie
	for _, cookie := range cookies {
		if cookie.Name == sessionCookie {
			sessionOnly = append(sessionOnly, cookie)
		}
	}
	w := req(t, f.handler, "GET", "/v1/me", "", sessionOnly, "", "")
	if w.Code != 200 || len(w.Result().Cookies()) != 2 {
		t.Fatal("missing CSRF cookie did not rotate the session")
	}
	var csrf string
	for _, cookie := range w.Result().Cookies() {
		if cookie.Name == csrfCookie {
			csrf = cookie.Value
		}
	}
	body := `{"code":"000000","source_mode":"sample","request_key":"automatic-session"}`
	if submit := req(t, f.handler, "POST", "/v1/runs", body, w.Result().Cookies(), csrf, origin); submit.Code != 202 {
		t.Fatal("repaired session cannot submit research", submit.Code, submit.Body.String())
	}
	if old := req(t, f.handler, "GET", "/v1/runs", "", cookies, "", ""); old.Code != 401 {
		t.Fatal("session with missing CSRF was not replaced")
	}
}

func TestUserTokenEndpointsRemoved(t *testing.T) {
	f := fixture(t)
	if w := req(t, f.handler, "GET", "/v1/runs", "", nil, "", ""); w.Code != 401 {
		t.Fatal("protected route accepted a request without a session")
	}
	for _, method := range []string{"POST", "DELETE"} {
		if w := req(t, f.handler, method, "/v1/sessions", `{"access_token":"ignored"}`, nil, "", origin); w.Code != 404 {
			t.Fatal("user-token endpoint still exists", method, w.Code)
		}
	}
}

func TestAPIRejectsMissingConfigAndDatabaseFailures(t *testing.T) {
	f := fixture(t)
	for _, cfg := range []Config{{}, {AllowedOrigin: "http://0.0.0.0:8080"}, {AllowedOrigin: origin + "/"}, {AllowedOrigin: "https://localhost"}} {
		if _, err := New(cfg, f.store, f.sessions); err == nil {
			t.Fatal("unsafe/missing API config accepted")
		}
	}
	f.sessions.err = errors.New("dsn secret")
	w := req(t, f.handler, "GET", "/v1/me", "", nil, "", "")
	if w.Code != 503 || len(w.Result().Cookies()) != 0 || strings.Contains(w.Body.String(), "dsn secret") {
		t.Fatal("repository failure did not fail closed")
	}
}

func TestPaginationArtifactIntegrityAndHostBoundaries(t *testing.T) {
	f := fixture(t)
	cookies, _ := localSession(t, f)
	for _, path := range []string{"/v1/runs?limit=101", "/v1/runs?limit=0", "/v1/runs?limit=1&limit=2", "/v1/runs?owner=local-b", "/v1/runs?before=run-b", "/v1/runs/run-a/events?after=-1", "/v1/runs/run-a/events?after=9223372036854775808", "/v1/runs/run-a/events?limit=0"} {
		if w := req(t, f.handler, "GET", path, "", cookies, "", ""); w.Code != 400 {
			t.Fatal("invalid pagination accepted", path, w.Code)
		}
	}
	if w := req(t, f.handler, "GET", "/v1/runs/run-a/events?after=1", "", cookies, "", ""); w.Code != 200 || !strings.Contains(w.Body.String(), `"events":[]`) {
		t.Fatal("empty events not a JSON array")
	}
	f.store.artifactData = []byte("corrupt")
	if w := req(t, f.handler, "GET", "/v1/runs/run-a/artifacts/"+f.store.artifactDigest, "", cookies, "", ""); w.Code != 503 {
		t.Fatal("artifact digest corruption was served")
	}
	r := httptest.NewRequest("GET", "http://evil.test:8080/v1/me", nil)
	for _, c := range cookies {
		r.AddCookie(c)
	}
	w := httptest.NewRecorder()
	f.handler.ServeHTTP(w, r)
	if w.Code != 403 {
		t.Fatal("DNS rebinding Host was accepted")
	}
	if w = req(t, f.handler, "POST", "/v1/runs/run-a/pause", `{}`, cookies, "", origin); w.Code != 403 {
		t.Fatal("S5 control endpoint accepted a mutation without CSRF")
	}
}
