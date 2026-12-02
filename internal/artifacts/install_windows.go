package artifacts

import "syscall"

// MoveFileW, unlike Go's replacing os.Rename implementation, fails if the
// destination already exists. The temporary source is in the same directory.
func installExclusive(source, target string) error {
	from, err := syscall.UTF16PtrFromString(source)
	if err != nil {
		return err
	}
	to, err := syscall.UTF16PtrFromString(target)
	if err != nil {
		return err
	}
	return syscall.MoveFile(from, to)
}
