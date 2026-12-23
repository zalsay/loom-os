package main

import (
	"crypto/sha256"
	"crypto/subtle"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"sync"
	"time"
	"unicode/utf8"
)

const appLimit = 65536
const catalogLimit = 64

var appID = regexp.MustCompile(`^[a-z][a-z0-9]*(\.[a-z0-9][a-z0-9-]*)+$`)
var appObject = regexp.MustCompile(`^[0-9a-f]{64}\.json$`)

type appListing struct {
	ID      string `json:"id"`
	Name    string `json:"name"`
	Version string `json:"version"`
	Size    int    `json:"size"`
	SHA256  string `json:"sha256"`
}

type appCatalog struct {
	Schema int          `json:"schema"`
	Apps   []appListing `json:"apps"`
}

type appStore struct {
	dir, token string
	publish    sync.Mutex
}

func inspectPackage(data []byte) (appListing, error) {
	var pkg struct {
		Manifest struct{ ID, Name, Version, Entry string }
		Files    []struct {
			Path    string
			Content *string
		}
	}
	bad := errors.New("invalid Loom App package")
	if !utf8.Valid(data) || json.Unmarshal(data, &pkg) != nil {
		return appListing{}, bad
	}
	m := pkg.Manifest
	v, err := parseVersion(m.Version)
	if err != nil || v.Channel != "stable" || len(m.ID) > 80 || !appID.MatchString(m.ID) ||
		len(m.Name) > 96 || strings.TrimSpace(m.Name) == "" || strings.IndexFunc(m.Name, func(r rune) bool { return r < 32 || r == 127 }) >= 0 {
		return appListing{}, bad
	}
	found := false
	for _, file := range pkg.Files {
		if !safeRelative(file.Path) || file.Content == nil {
			return appListing{}, bad
		}
		if file.Path == m.Entry {
			found = true
		}
	}
	if !found {
		return appListing{}, bad
	}
	return appListing{m.ID, m.Name, m.Version, len(data), fmt.Sprintf("%x", sha256.Sum256(data))}, nil
}

func (s *appStore) catalog() (appCatalog, error) {
	var c appCatalog
	raw, err := os.ReadFile(filepath.Join(s.dir, "catalog.json"))
	if errors.Is(err, os.ErrNotExist) {
		return appCatalog{1, []appListing{}}, nil
	}
	if err != nil {
		return c, err
	}
	if json.Unmarshal(raw, &c) != nil || c.Schema != 1 || c.Apps == nil {
		return c, errors.New("invalid catalog")
	}
	return c, nil
}

// Readers see the previous catalog until the entire new package is available.
func (s *appStore) commit(name string, data []byte) error {
	if err := os.MkdirAll(s.dir, 0755); err != nil {
		return err
	}
	f, err := os.CreateTemp(s.dir, ".incoming-")
	if err != nil {
		return err
	}
	defer os.Remove(f.Name())
	_, err = f.Write(data)
	if err == nil {
		err = f.Chmod(0644)
	}
	if err == nil {
		err = f.Sync()
	}
	closeErr := f.Close()
	if err != nil {
		return err
	}
	if closeErr != nil {
		return closeErr
	}
	return os.Rename(f.Name(), filepath.Join(s.dir, name))
}

func (s *appStore) add(item appListing, data []byte) (int, string) {
	s.publish.Lock()
	defer s.publish.Unlock()
	c, err := s.catalog()
	if err != nil {
		return 500, "cannot read catalog"
	}
	index := len(c.Apps)
	for i, old := range c.Apps {
		if item.ID != old.ID {
			continue
		}
		v, _ := parseVersion(item.Version)
		prior, err := parseVersion(old.Version)
		if err != nil || v.Compare(prior) <= 0 {
			return 409, "publish a newer App version"
		}
		index = i
		break
	}
	if index == len(c.Apps) {
		if index >= catalogLimit {
			return 409, "catalog full"
		}
		c.Apps = append(c.Apps, item)
	} else {
		c.Apps[index] = item
	}
	sort.Slice(c.Apps, func(i, j int) bool { return c.Apps[i].ID < c.Apps[j].ID })
	body, err := json.Marshal(c)
	if err != nil || len(body) > appLimit {
		return 413, "catalog too large"
	}
	if s.commit(item.SHA256+".json", data) != nil || s.commit("catalog.json", body) != nil {
		return 500, "publication failed"
	}
	return 201, ""
}

func (s *appStore) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	name := strings.TrimPrefix(r.URL.Path, "/store/")
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-store")
	switch {
	case name == "publish" && r.Method == http.MethodPost:
		if s.token == "" || subtle.ConstantTimeCompare([]byte(r.Header.Get("Authorization")), []byte("Bearer "+s.token)) != 1 {
			jsonError(w, 401, "publisher access required")
			return
		}
		_ = http.NewResponseController(w).SetReadDeadline(time.Now().Add(20 * time.Second))
		data, err := io.ReadAll(http.MaxBytesReader(w, r.Body, appLimit))
		if err != nil {
			jsonError(w, 413, "cannot read App (max 64 KiB)")
			return
		}
		item, err := inspectPackage(data)
		if err != nil {
			jsonError(w, 422, err.Error())
			return
		}
		status, msg := s.add(item, data)
		if status != 201 {
			jsonError(w, status, msg)
			return
		}
		w.WriteHeader(status)
		_ = json.NewEncoder(w).Encode(item)
	case name == "catalog.json" && r.Method == http.MethodGet:
		c, err := s.catalog()
		if err != nil {
			jsonError(w, 500, "cannot read catalog")
			return
		}
		body, _ := json.Marshal(c)
		w.Header().Set("Content-Length", fmt.Sprint(len(body)))
		_, _ = w.Write(body)
	case appObject.MatchString(name) && r.Method == http.MethodGet:
		data, err := os.ReadFile(filepath.Join(s.dir, name))
		if err != nil {
			jsonError(w, 404, "App not found")
			return
		}
		w.Header().Set("Cache-Control", "public, max-age=31536000, immutable")
		w.Header().Set("Content-Length", fmt.Sprint(len(data)))
		_, _ = w.Write(data)
	default:
		jsonError(w, 404, "not found")
	}
}
