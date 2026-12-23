package main

import (
	"encoding/json"
	"fmt"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestAppPublication(t *testing.T) {
	dir := t.TempDir()
	store := &appStore{dir: dir, token: "publisher"}
	call := func(path, body, token string, code int) string {
		t.Helper()
		method := "GET"
		if body != "" {
			method = "POST"
		}
		r := httptest.NewRequest(method, "/store/"+path, strings.NewReader(body))
		r.Header.Set("Authorization", "Bearer "+token)
		w := httptest.NewRecorder()
		store.ServeHTTP(w, r)
		if w.Code != code {
			t.Fatalf("%s: %d %s", path, w.Code, w.Body.String())
		}
		return w.Body.String()
	}
	pkg := func(v string) string {
		return fmt.Sprintf(`{"manifest":{"id":"org.demo","version":"%s","name":"Demo","entry":"main.lua","schema":1,"api":"0.1","min_loom_os":"0.1.0"},"files":[{"path":"main.lua","content":"return {}"}]}`, v)
	}
	old := pkg("1.9.0")
	call("publish", old, "", 401)
	call("publish", strings.Repeat(" ", 65537), "publisher", 413)
	call("publish", strings.Replace(old, "org.demo", "../bad", 1), "publisher", 422)
	var first appListing
	if json.Unmarshal([]byte(call("publish", old, "publisher", 201)), &first) != nil {
		t.Fatal("invalid listing")
	}
	call("publish", old, "publisher", 409)
	call("publish", pkg("1.10.0"), "publisher", 201)
	call("publish", old, "publisher", 409)
	store = &appStore{dir: dir}
	call("publish", pkg("2.0.0"), "", 401)
	var c appCatalog
	if json.Unmarshal([]byte(call("catalog.json", "", "", 200)), &c) != nil || len(c.Apps) != 1 || c.Apps[0].Version != "1.10.0" {
		t.Fatal(c)
	}
	if call(first.SHA256+".json", "", "", 200) != old || call(c.Apps[0].SHA256+".json", "", "", 200) != pkg("1.10.0") {
		t.Fatal("object mutated")
	}
	call("../catalog.json", "", "", 404)
}
