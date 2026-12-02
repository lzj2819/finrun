//go:build !windows

package artifacts

import "os"

func installExclusive(source, target string) error { return os.Link(source, target) }
