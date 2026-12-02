# 运行状态机（自动生成，勿手改）

来源：`internal/taskstore/state_machine.go` 的转换表。重新生成：
`go test ./internal/taskstore -run TestRunStateMachineDiagram -update-state-diagram`。

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> starting: claim
    starting --> running: start
    starting --> failed: finish
    starting --> cancelled: finish
    starting --> interrupted: recover
    running --> succeeded: finish
    running --> succeeded: publish
    running --> failed: finish
    running --> paused: finish
    running --> cancelled: finish
    running --> interrupted: recover
    running --> checkpoint_ready: finish (仅旧链)
    paused --> queued: resume
    interrupted --> queued: resume
    queued --> paused: pause
    queued --> cancelled: cancel
    paused --> cancelled: cancel
    interrupted --> cancelled: cancel
    checkpoint_ready --> [*]
    succeeded --> [*]
    failed --> [*]
    cancelled --> [*]
```
