// Optional local CAS bridge. Use a single-use service redirect, never export the cookie jar.
package main

import (
	"context"
	"encoding/json"
	"net/url"
	"os"
	"strings"
	"time"

	"github.com/mohan-zeyu/golang-login-zju/zju"
)

const service = "https://jxzygl.zju.edu.cn/zypt/loading?redirect=/teacher/roomLoan"

func main() {
	var credentials [2]string
	if json.NewDecoder(os.Stdin).Decode(&credentials) != nil || credentials[0] == "" || credentials[1] == "" {
		os.Exit(1)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 25*time.Second)
	defer cancel()
	am := zju.NewZJUAM(credentials[0], credentials[1], zju.WithRedirectsDisabled())
	location, err := am.Att(ctx, "https://zjuam.zju.edu.cn/cas/login?service="+url.QueryEscape(service))
	if err != nil {
		os.Exit(2)
	}
	u, err := url.Parse(location)
	if err != nil || u.Scheme != "https" || u.Host != "jxzygl.zju.edu.cn" || u.Path != "/zypt/loading" {
		os.Exit(3)
	}
	ticket := u.Query().Get("ticket")
	if !strings.HasPrefix(ticket, "ST-") {
		os.Exit(4)
	}
	// stdout is a private pipe to the launcher. Discard upstream diagnostic lines there.
	_ = json.NewEncoder(os.Stdout).Encode(service + "&ticket=" + url.QueryEscape(ticket))
}
