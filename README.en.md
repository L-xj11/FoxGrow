# FoxGrow｜Nine-Tailed Fox Smart Connect

Free & Open Source Decentralized Communication + Personal AI Asset System

[中文](README.md) | [English](README.en.md)

---

## A Note From the Founder (Honest Truth About My Situation)

Hello everyone, I am the founder of this project — **a complete beginner: I don't know how to code, can't read English, and can't write code**.

All GitHub uploads, file organization, copywriting, architectural ideas, and content summaries for this project are **entirely completed with the assistance of AI agents**. I personally cannot write code or read English technical documentation.

My reason for starting this project is **not to make big money, not to commercialize and monetize, but to leave a path for ordinary people**.

We are in the AI era, where platforms and capital are growing increasingly powerful:
- Personal data, chats, files, memories, and skills are easily controlled by centralized platforms
- Ordinary people are becoming tools to be harvested, exploited, and manipulated

I want to build a tool that is: **free, open source, locally controlled, keeps data on personal devices, protects personal assets, protects privacy, and protects your own abilities**.
In one sentence: **an asset protection application for ordinary people**.

What I can do:
- Provide direction, vision, Chinese documentation, repository maintenance, coordination and communication
- Stick to open source, respect all protocols and all contributors
- Listen, don't interfere blindly, don't cause trouble, always grateful

What I cannot do:
- Write code, write in English, do technical development, solve low-level problems
**All technical implementation relies entirely on open source experts, senior developers, and community collaboration.**

---

## About Commercialization (Practical, Restrained, Transparent)

I solemnly commit:
- Core features will always be free, always open source, permanently free of charge, permanently open
- In the future, minimal, restrained, non-intrusive advertising or small donations may be introduced
- All revenue goes entirely to project maintenance: servers, bandwidth, domains, developer subsidies, community operations
- Never abuse user data, never charge excessively, never betray the original intention of protecting ordinary people

The only goal: **to keep the project alive long-term, have a maintenance team, enable continuous iteration, and truly help ordinary people.**

---

## One-Sentence Positioning

A **free, open source, local data sovereignty-first** P2P private communication + Personal AI Asset System.
- Not an APP, not SaaS, not a centralized platform
- Data stays entirely on local devices; the cloud borrows compute only, never touches privacy
- Completely free, open source, protecting personal assets and privacy

---

## Project Vision

Reclaim your personal data sovereignty:
- Chats, files, AI memories, skills — **all under your own control**
- Decentralized, no platform monopoly, no data breach risk
- An **asset protection infrastructure for ordinary people** in the AI era

---

## Project Architecture (Six Layers)

The codebase follows this six-layer architecture:

Layer 6 — Entry Layer
  CLI tools, Web admin console, unified API interface, application entry point

Layer 5 — Orchestration Layer
  Agent orchestration engine, skill registry center

Layer 4 — Business Layer
  Evolution learning engine, enterprise feature modules

Layer 3 — Network Layer
  IPFS distributed storage client, QR code device pairing, resumable file transfer protocol, P2P peer discovery

Layer 2 — Core Layer
  Berty gRPC communication client, device identity management (Ed25519 keys), multi-environment configuration, authentication and authorization, remote desktop integration

Layer 1 — Infrastructure Layer
  Daemon (six-state machine), system monitoring, structured logging, Docker containerization, one-click deployment script

For public-facing communication, a three-layer description is used: Private Communication Layer (corresponds to Network + Core), Personal AI Asset Layer (corresponds to Orchestration + Business), Business Monetization Layer (Entry Layer and above).

---

## Tech Stack

- Communication: Berty (based on go-libp2p, 9k+ stars, actively maintained)
- AI Execution: Hermes Agent (Python, full local source code)
- Remote Desktop: rustdesk (Rust, mature open source project)
- Cross-platform: Windows / macOS / Linux / Android

---

## Current Development Status

- Code skeleton: Complete six-layer architecture, 27 Python modules, 10,784 lines of code
- Tests: All 126 tests passing
- Berty node: Compiled from source on macOS, daemon running and online

---

## Current Project Limitations

All limitations below have been verified through actual code inspection and runtime confirmation — they are not speculation.

1. **End-to-end integration testing not yet done.** The Berty daemon is running successfully on one node, but the project currently has only one device with one node. The code for peer discovery, private messaging, and file transfer between two devices is fully written, but a second node is needed to actually verify that messages can be sent and received.

2. **Network-restricted build environment.** The Berty communication backend relies on network access to Docker Hub and the Go proxy, which are blocked in China. Compilation requires a domestic mirror proxy (goproxy.cn). This raises the barrier for other developers building the project in restricted network environments.

3. **IPFS node not deployed.** The file transfer module depends on IPFS (kubo) for underlying storage. The transfer code is written but has not been end-to-end tested yet. This dependency is documented and does not affect communication features that don't involve file transfer.

4. **OpenHuman memory service not deployed.** Memory storage is a Layer 2 capability. Hermes memory plugins exist as an alternative, but the OpenHuman daemon is not running and its JSON-RPC interface is unavailable.

5. **Remote desktop not verified.** The rustdesk bridge depends on Layer 1 communication channels being established. The bridge code is written but the full chain has never been run.

6. **Copy documentation needs correction.** Earlier versions referenced rust-libp2p (the actual codebase uses Berty), the OpenClaw skill count was outdated, and test pass rate data has been updated. These don't affect code execution but present inaccurate information to readers.

7. **Business layer not started.** The project is currently focused on technical validation of Layer 1 (communication) and Layer 2 (AI assets). The business layer — QR authorization, traceless onboarding, payment integration — has not begun development.

---

## Acknowledgments to Open Source Projects

This project stands on the shoulders of giants. All technical capabilities come from the following open source projects. We express our sincere gratitude and strictly comply with all upstream open source licenses.

### Berty (github.com/berty/berty)

The core foundation of FoxGrow's communication layer. Berty is a complete P2P encrypted communication framework based on go-libp2p, available on App Store and Google Play, and still actively maintained. All five network layer modules — peer communication client, QR code pairing, peer discovery, file transfer, and resumable transfer — are built on Berty's gRPC API.

Code reference: gRPC calls to the berty daemon API, wrapped in core/berty_client.py as Python-callable communication interfaces.

### Hermes Agent (github.com/NousResearch/hermes-agent)

The execution engine foundation for FoxGrow's second layer. Hermes is a full-featured Python AI agent framework. The project directly references its AIAgent as the skill execution engine and adopts its SKILL.md format as the skill package standard. Hermes' tools/ (40+ tool implementations), plugins/memory/ (8 memory backends), and plugins/platforms/ (20+ platform adapters) are all directly reused.

Code reference: The agent/ module directly references Hermes' run_agent.py and tool system.

### rustdesk (github.com/rustdesk/rustdesk)

The underlying implementation for FoxGrow's remote desktop capability. rustdesk is a mature open source remote desktop project with a complete P2P connection protocol. In FoxGrow, the Berty channel is used only to transmit connection credentials; actual screen sharing and keyboard/mouse control use rustdesk's own protocol.

Code reference: core/rustdesk.py encapsulates credential transmission and launch logic.

### go-libp2p / IPFS (Protocol Labs)

The P2P network infrastructure underlying Berty. The project indirectly uses Kademlia DHT, Gossipsub, Noise encryption, NAT traversal, mDNS discovery, and other libp2p protocol modules through Berty. The file transfer module uses IPFS (kubo) for decentralized file storage and distribution.

### OpenClaw

A reference source for FoxGrow's skill system. Its SKILL.md format and evolution mechanism provided design references for FoxGrow's skill package management and version evolution.

### Development Toolchain

- ruff (lint + auto-fix)
- black (code formatting)
- mypy (type checking)
- isort (import sorting)
- pre-commit (Git hooks automation)
- pytest (test framework)

---

## License

MIT License
