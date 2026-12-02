package runtimeapp

import "testing"

func TestResearchV28RealContainerFlow(t *testing.T) {
	testResearchRealContainerFlow(t, false, false, false, false, false, false, false, true)
}

func TestResearchV28LocalLiveContainerGate(t *testing.T) {
	testResearchRealContainerFlow(t, false, false, false, false, false, false, false, true, true)
}
