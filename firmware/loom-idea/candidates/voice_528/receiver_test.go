// Used by verify.py via a Go build overlay; never copied into ai-education.
package modelrequest

import (
	"bytes"
	"net/http"
	"os"
	"strings"
	"testing"
)

func TestLoom528VoicePayload(t *testing.T) {
	for _, name := range []string{"2", "640", "1280", "1920", "256000"} {
		t.Run(name, func(t *testing.T) {
			raw, err := os.ReadFile(os.Getenv("LOOM_VOICE_FIXTURES") + "/" + name + ".json")
			if err != nil {
				t.Fatal(err)
			}
			req, status := parseResponsesAudio(raw, responsesAudioBearer)
			if status != http.StatusOK || req.alias != "pad" || len(req.input) != 0 ||
				!strings.Contains(req.payload["instructions"].(string), "ESP-Claw") {
				t.Fatalf("receiver refused Loom request: status=%d alias=%s", status, req.alias)
			}
			if !bytes.HasPrefix(req.wav, []byte("RIFF")) || len(req.wav) < 46 {
				t.Fatal("missing PCM WAV")
			}
			for i, sample := range req.wav[44:] {
				if sample != byte(i) {
					t.Fatalf("bad PCM byte at %d", i)
				}
			}
		})
	}
}
