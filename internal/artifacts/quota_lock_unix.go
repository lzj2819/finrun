//go:build !windows

package artifacts

import (
	"golang.org/x/sys/unix"
	"os"
)

func lockQuotaFile(f *os.File) error   { return unix.Flock(int(f.Fd()), unix.LOCK_EX) }
func unlockQuotaFile(f *os.File) error { return unix.Flock(int(f.Fd()), unix.LOCK_UN) }
