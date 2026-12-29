# OwnMachine feature research and proposed roadmap

December 29, 2026 · Based on [OwnMachine 1.2.1](https://github.com/rbur0425/ownmachine/tree/de8ad4367d4a31423446af47ade70790a7ecdc34) · Proposal for discussion

> Give your AI its own computer. Send it work, watch what it does, take over when needed, and recover its workspace when something goes wrong.

## Product direction

Focus OwnMachine on a persistent, private computer that an agent can use for days at a time. Users should be able to delegate work, intervene when necessary, retrieve the results and recover the workspace.

Hermes already offers a [Linux Bot Screen](https://hermesagent.com/docs/user-guide/features/bot-screen) with live viewing, human takeover and persistent browser profiles. Its documentation explains that screens can share the host user account, files and network. OwnMachine's strongest advantage is a separate VM with a choice of operating systems, persistent storage and independent human control. The [current README](https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/README.md) describes the supported macOS, Omarchy and Windows configurations.

This assessment draws on the plugin implementation, existing acceptance tests, GitHub CLI searches of Hermes issues and pull requests, web research and comparable products. Upstream issues describe individual reports about Hermes. They provide useful examples of user needs, but do not establish how common those needs are among OwnMachine users. Value and effort ratings are estimates. The release numbers below are suggestions, not commitments.

## Priorities at a glance

| Rank | Feature | User value | Effort |
|---|---|---|---|
| 1 | Private human takeover | Very high | Small–medium |
| 2 | File transfer between Hermes and the VM | Very high | Medium |
| 3 | VM snapshots and rollback | Very high | Large |
| 4 | Interactive approval requests | Very high | Medium |
| 5 | VM sleep and resume | High | Medium |
| 6 | Reliable visual clicking | Very high | Medium |
| 7 | Ubuntu desktop support | High | Medium–large |
| 8 | Session history and replay | High | Medium |
| 9 | Multiple VM management | High | Large |
| 10 | Guided installation wizard | Very high | Large |
| 11 | Application-specific automation profiles | High | Medium |
| 12 | Disposable task environments | High | Large |

The ranking reflects potential user value, effort and dependencies. The recommended delivery order starts with privacy and reliability, then file exchange and approvals. All commands, controls and policies proposed below are examples of future behavior.

## 1. Private human takeover

**Build this first.** People taking over a desktop to enter a password or authentication code need to know exactly what the agent can still observe.

The current [provider](https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/plugin/ownmachine/provider.py) blocks agent input during human control. A local check with the [mock provider fixture](https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/tests/test_native_provider.py) showed that reads remained available after transferring control to the human.

| Operation during human takeover | Observed provider behavior |
|---|---|
| Type text | Blocked with `human_takeover` |
| Capture a screenshot | Returned a 100 × 100 fixture image |
| List windows | Returned one fixture window |

The check used synthetic data. It establishes provider behavior only. It did not demonstrate live credential exposure or test every layer of a deployed system.

Add a **Private Mode** control to the viewer. While active, refuse agent screenshots, accessibility reads, app and window discovery, and input. Keep the operator's viewer usable, show a persistent privacy indicator and suspend any recording. Discard results from reads that began before the handoff but finish afterward. Require explicit handback and a fresh capture before the next agent action.

[Hermes Bot Screen](https://hermesagent.com/docs/user-guide/features/bot-screen) already refuses captures during takeover. OwnMachine should offer at least equivalent protection and describe which access paths the control covers.

## 2. File transfer between Hermes and the VM

> Open this Excel spreadsheet in your Windows VM, generate a report, export it as a PDF and send it back to me.

The [viewer documentation](https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/docs/viewer-lifecycle.md) lists file transfer and clipboard synchronization as unsupported. Add dedicated guest inbox and outbox directories with commands such as the following.

```text
/ownmachine upload invoice.xlsx
/ownmachine files
/ownmachine download report.pdf
```

Support drag-and-drop uploads through the viewer and return completed files through Hermes. Limit file size, check integrity, require explicit approval for sensitive exports and restrict access to the exchange directories. Keep the rest of the host filesystem outside the exchange.

This would support document processing, accounting software, desktop application testing and workflows involving proprietary applications. [Browserbase downloads](https://docs.browserbase.com/platform/browser/files/downloads) provide a useful browser-based comparison.

## 3. VM snapshots and rollback

> Create a checkpoint, install the software, test it, and restore the original environment afterward.

```text
/ownmachine snapshot before-install
/ownmachine snapshots
/ownmachine restore before-install
```

Start with powered-off Linux KVM guests. Qualify each additional hypervisor separately. Offer named checkpoints, optional checkpoints before approved risky tasks, storage usage reporting, retention policies and a known-good recovery baseline. Preview which state a restore will discard and obtain explicit confirmation.

**Restoring a VM cannot undo external actions** such as sent emails, purchases or submitted forms. Make that limitation visible before restoration. The [plugin's current qualification notes](https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/plugin/README.md) identify guest backup and restore as outside the verified scope.

## 4. Interactive approval requests

When an agent reaches a step that needs a person, send a notification through the user's approved Hermes channel, such as Telegram.

> **OwnMachine needs your attention**
>
> The Windows VM is waiting for Microsoft authentication.
>
> **Open desktop** · **Remind me later** · **Cancel task**

The operator opens the private viewer, completes the step and explicitly hands back control. Hermes then observes the current screen before continuing. Keep credentials and private viewer secrets out of chat. Never treat a timeout as approval or repeat an action whose outcome is uncertain.

Build on the existing [control leases](https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/plugin/ownmachine/lease.py), viewer, [setup reminders](https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/plugin/ownmachine/reminders.py) and gateway integration. Pair this with private takeover.

Related Hermes requests cover [live login handoff #92524](https://github.com/NousResearch/hermes-agent/issues/92524), [headed cloud sessions #108592](https://github.com/NousResearch/hermes-agent/issues/108592) and [clipboard problems during takeover #123089](https://github.com/NousResearch/hermes-agent/issues/123089).

## 5. VM sleep and resume

OwnMachine preserves files across normal shutdowns. Where the hypervisor supports it, preserve working memory, open applications and tabs as well. [Hermes issue #176622](https://github.com/NousResearch/hermes-agent/issues/176622) describes the disruption of reconstructing an active desktop after an idle shutdown.

```text
/ownmachine sleep
/ownmachine wake
/ownmachine status
```

An example opt-in policy could work as follows.

| Inactivity or event | Example action |
|---|---|
| 15 minutes | Reduce viewer activity |
| 30 minutes | Suspend an eligible idle VM |
| 24 hours | Notify the operator that the VM remains suspended |
| Next task | Resume and verify desktop readiness |

Avoid suspending during active work, human control or unresolved input. On wake, invalidate old targets and recheck control ownership. [Hermes issue #176621](https://github.com/NousResearch/hermes-agent/issues/176621) illustrates why stale control state matters. This feature is particularly useful for multi-VM hosts. Cloud savings depend on the provider's billing policy.

## 6. Reliable visual clicking and screenshot optimization

[OwnMachine's hardware acceptance notes](https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/docs/hardware-acceptance.md) record a model-driven pixel capture expiring before use. The [native provider](https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/docs/native-provider.md) already binds pixel input to captures and invalidates outdated targets. Preserve those safeguards.

- Prefer accessibility targets when reliable. Tell the agent when its visual target has expired.
- Support region-specific screenshots and zoom for small controls. Map coordinates back to the exact source frame.
- Apply provider-aware screenshot byte budgets and explain when an image cannot be delivered.
- Distinguish input delivery from a verified screen change. Explain failures and request a fresh observation when necessary.
- Never automatically replay an uncertain click or other mutating action.

Validate with a real model on a task that requires pixel input, including a deliberately expired capture and a moved window. Record success rates and time from capture to action.

| Hermes report | Design lesson |
|---|---|
| [#173413](https://github.com/NousResearch/hermes-agent/issues/173413) | Bind coordinate clicks to the frame the model actually saw. |
| [#133596](https://github.com/NousResearch/hermes-agent/issues/133596) | Check encoded screenshot size before provider submission. |
| [#147082](https://github.com/NousResearch/hermes-agent/issues/147082) | Deduplicate only after confirming an image reached the model. |
| [#112734](https://github.com/NousResearch/hermes-agent/issues/112734) | Track which observation authorized an operation and where time was spent. |

Some fixes belong in Hermes core. Use the [current computer-use contract](https://hermesagent.com/docs/user-guide/features/computer-use) to determine which checks the plugin can enforce independently.

## 7. Ubuntu desktop support

Ubuntu is already on [OwnMachine's roadmap](https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/README.md#roadmap). Prioritize an Ubuntu LTS guest on Linux KVM with one qualified desktop environment before expanding to further operating systems.

Target software development, browser automation, application testing, office work and hosted desktops for people unfamiliar with Arch Linux or Omarchy. The main engineering work is validating graphical input, permissions, desktop automation and recovery across guest updates. Publish the tested desktop, display server and driver versions.

## 8. Session history and replay

An activity timeline would make it easier to understand where a task failed and what the agent already did. A viewer might show the following example.

```text
10:01:14  Opened Chrome
10:01:19  Navigated to application
10:01:27  Selected Reports
10:01:32  Requested human authentication
10:03:01  Human returned control
10:03:18  Exported report.pdf
10:03:22  Task completed
```

Start with event metadata, failed-action inspection, execution duration and model latency. Add optional screenshot timelines, before-and-after comparisons and downloadable reports. Keep recording opt-in, local by default and subject to automatic expiration. Exclude private sessions and sensitive typed content. Replay should display recorded events without executing actions again.

[Amazon Bedrock AgentCore session recording and replay](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/browser-session-recording.html) provides a useful comparison for debugging and auditing.

## 9. Multiple VM management

Let one Hermes installation select among independent workspaces.

```text
/ownmachine list
/ownmachine use windows-office
/ownmachine use ubuntu-dev
/ownmachine use macos-testing
```

Give each VM separate permissions, state, credential configuration and control ownership. Clearly display the selected VM in chat and in the viewer. Bind active tasks and outstanding approvals to their original VM so changing the selected machine cannot redirect an action.

## 10. Guided installation wizard

Extend [existing guided setup](https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/docs/community-setup.md) into a single workflow covering host capability detection, OS selection, resource allocation, network validation, SSH pairing, viewer setup, permission verification and a final interactive acceptance test.

Keep administrator actions, guest consent and manual sign-in explicit. Explain each failure with the next safe step and support resuming after an interruption. Measure time to first successful capture and where users abandon setup. Installation complexity is a plausible adoption barrier, but direct user evidence is limited.

## 11. Application-specific automation profiles

Publish tested workflows for Excel, Word, Chrome, Firefox, LibreOffice, Visual Studio Code, Finder and Windows File Explorer. Start with a small number of repeatable tasks such as saving a spreadsheet as PDF or downloading and locating a report.

Each profile should describe supported application versions, reliable interaction methods, known limitations, controls that require foreground input and how to verify the result. Keep profiles within the existing permission and handoff rules.

## 12. Disposable task environments

> Create a temporary Windows machine, test this installer, collect the screenshots and logs, then destroy the machine.

Combine a qualified baseline, cloning, controlled file exchange and explicit cleanup. Show which artifacts will survive, verify their export and prevent destruction of a persistent workspace by mistake. A failed export should preserve the temporary VM for review. This would help developers and QA engineers run repeatable installation and regression tests.

## Suggested release roadmap

| Proposed version | Focus | Features |
|---|---|---|
| v1.3.0 | Privacy and reliability | Private takeover, capture diagnostics, visual-click reliability |
| v1.4.0 | Productivity | File exchange, interactive approval requests |
| v1.5.0 | Recovery | Snapshots, rollback, suspend and resume |
| v1.6.0 | Accessibility | Ubuntu support and guided installation |
| v1.7.0 | Observability | Activity history, optional replay, performance metrics |
| v2.0.0 | Workspace management | Multiple VMs, templates and disposable environments |

## Recommended first five investments

1. **Private human takeover** closes the observed gap in what an agent can read during a handoff.
2. **File transfer** lets users send source material and receive usable deliverables.
3. **Reliable visual clicking** improves the odds that a real model can finish a desktop task.
4. **Interactive approvals** let an operator step in only when needed.
5. **Snapshots and rollback** give users a recovery path for changes inside the guest.

## Source directory

Full URLs are included for readers using the raw Markdown file. OwnMachine links use the reviewed commit so the evidence remains reproducible. Hermes documentation and issue discussions can change over time.

### OwnMachine implementation and acceptance evidence

- Reviewed repository revision — https://github.com/rbur0425/ownmachine/tree/de8ad4367d4a31423446af47ade70790a7ecdc34
- Current feature overview — https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/README.md
- Product scope and roadmap — https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/README.md#roadmap
- Plugin capabilities and qualification limits — https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/plugin/README.md
- Provider capture and input handling — https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/plugin/ownmachine/provider.py
- Provider tests and mock transport — https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/tests/test_native_provider.py
- Control ownership — https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/plugin/ownmachine/lease.py
- Setup reminders — https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/plugin/ownmachine/reminders.py
- Viewer controls and limits — https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/docs/viewer-lifecycle.md
- Native provider contract — https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/docs/native-provider.md
- Hardware and model acceptance — https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/docs/hardware-acceptance.md
- Guided installation — https://github.com/rbur0425/ownmachine/blob/de8ad4367d4a31423446af47ade70790a7ecdc34/docs/community-setup.md

### Hermes documentation and GitHub issues

- Bot Screen — https://hermesagent.com/docs/user-guide/features/bot-screen
- Computer Use — https://hermesagent.com/docs/user-guide/features/computer-use
- Live login handoff — https://github.com/NousResearch/hermes-agent/issues/92524
- Headed cloud sessions — https://github.com/NousResearch/hermes-agent/issues/108592
- Clipboard during takeover — https://github.com/NousResearch/hermes-agent/issues/123089
- Sleep and resume — https://github.com/NousResearch/hermes-agent/issues/176622
- Previous-boot control lease — https://github.com/NousResearch/hermes-agent/issues/176621
- Capture-bound clicks — https://github.com/NousResearch/hermes-agent/issues/173413
- Screenshot payload limits — https://github.com/NousResearch/hermes-agent/issues/133596
- Screenshot deduplication — https://github.com/NousResearch/hermes-agent/issues/147082
- Computer-use state and timing — https://github.com/NousResearch/hermes-agent/issues/112734

### Comparable products

- Browserbase downloads — https://docs.browserbase.com/platform/browser/files/downloads
- Amazon Bedrock AgentCore recording and replay — https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/browser-session-recording.html
