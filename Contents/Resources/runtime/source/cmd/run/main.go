// run.exe starts the adjacent Sapp0 app in the foreground, forwarding CLI arguments.
package main

import (
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
)

func launch() error {
	self, err := os.Executable()
	if err != nil {
		return err
	}
	root := filepath.Dir(self)
	server := filepath.Join(root, "Contents", "Resources", "server.py")
	if _, err := os.Stat(server); err != nil {
		return errors.New("keep run.exe next to the Contents folder from Sapp0.app")
	}
	for _, candidate := range []string{"py", "python3", "python"} {
		path, err := exec.LookPath(candidate)
		if err != nil {
			continue
		}
		args := []string{}
		if candidate == "py" {
			args = append(args, "-3")
		}
		probe := exec.Command(path, append(append([]string{}, args...), "-c", "import sys; sys.exit(sys.version_info < (3,9))")...)
		if probe.Run() != nil {
			continue
		}
		args = append(args, server)
		args = append(args, os.Args[1:]...)
		cmd := exec.Command(path, args...)
		cmd.Dir = root
		cmd.Stdin = os.Stdin
		cmd.Stdout = os.Stdout
		cmd.Stderr = os.Stderr
		return cmd.Run()
	}
	return errors.New("install Python 3.9 or newer and enable its Python launcher or PATH entry")
}
func main() {
	if err := launch(); err != nil {
		fmt.Fprintln(os.Stderr, "Sapp0:", err)
		os.Exit(1)
	}
}
