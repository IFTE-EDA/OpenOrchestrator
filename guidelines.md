# OpenOrchestrator Guidelines

This document serves as the strict source of truth and rulebook for the architectural design, development, and maintenance of the OpenOrchestrator project. All developers and AI assistants must adhere to these guidelines to maintain system integrity, separation of concerns, and stable communication patterns.

## 1. Architectural Overview

OpenOrchestrator is designed as a Multi-Bus Monitor and automation hub that strictly separates views, communication logic, and external tool interfaces.

* **GUI Layer (`gui_modules`)**: The `MainWindow` acts primarily as a view container and event router, delegating heavy business logic, dialog management, and menu creation to dedicated controllers like `ToolController` to maintain a clean architecture.
* **Communication Layer (`communication_modules`)**: Serves as the nervous system of the application. The `EventBus` acts as the central hub for all communication.
* **Interfaces (`interfaces`)**: External tools connect to the orchestrator via standard interface wrappers. These interfaces manage process lifecycles, environment variables, and standard I/O or TCP socket communication.

## 2. Communication & Event Handling

The communication architecture strictly dictates how modules interact, utilizing a split-bus model to prevent infinite loops and ensure data integrity.

* **The Event Bus (`event_bus.py`)**: Distinguishes between raw Events and verified Actions.
* `event_signal`: Used for raw data, heartbeats, and status logs from any source.
* `action_signal`: EXCLUSIVE to verified user intent (broadcast only by the Event Inspector).
* Modules should publish by calling `publish_event` or `publish_action`.


* **Server/Client Communication Model**: Communication with external tools relies on TCP sockets with robust fragmentation handling and message queuing. If a client is disconnected, messages are stored in a `message_queue` and flushed immediately upon reconnection.
* **Extensibility**: The system is built for highly versatile, multi-client scaling. Klayout will not be the only client that can connect to the server. The architecture must dynamically support diverse tool clients connecting simultaneously, utilizing the agnostic event routing and standardized JSON messaging payloads.

## 3. Interface Design Rules

Creating new interfaces for external tools requires adhering to the foundational base classes to ensure unified process control.

* **Base Class Inheritance**: All new tool interfaces must inherit from `BaseCommModule` or `AbstractTCPServer` (if requiring socket communication).
* **Required Implementations**: Subclasses must implement the following abstract methods from `BaseCommModule`:
* `perform_heartbeat_check()`: Verifies process and connection health.
* `register_cli_methods()`: Injects tool-specific commands into the main window namespace.
* `send_message(data)`: Transmits data to the connected editor.
* `_on_action_received(...)`: Handles verified actions safely to prevent loops.


* **Process Management**: Interfaces must utilize the built-in `launch` and `kill` methods, which provide soft (SIGTERM) and hard (SIGKILL) process termination with timeout handling.

## 4. GUI Development Guidelines

The GUI must remain as thin as possible, acting only as a visual representation of the underlying state.

* **No Business Logic in Views**: The `MainWindow` should never execute file I/O, process management, or complex parsing directly. These tasks belong to `ToolController`, `LVSManager`, or the specific interface modules.
* **Asynchronous Updates**: UI components respond strictly to signals emitted by the `EventBus`. For example, connection LEDs update only in response to `HEARTBEAT_REPORT` events rather than polling the sockets directly.
* **Controller Proxies**: UI actions (like clicking a menu item) should call bridge methods on `MainWindow`, which in turn delegate to `ToolController` (e.g., `load_project_schematic()`).

## 5. Rules for LLMs and Developers

When writing code for OpenOrchestrator, adhere strictly to the following checklist to avoid structural degradation:

### Strict Checklist for New Features

1. **Does this feature bypass the `EventBus`?** If yes, rewrite it. Direct method calls between disparate modules (e.g., KLayout interface directly modifying the Xschem interface) are strictly forbidden. Use `publish_event` or `publish_action`.
2. **Is this business logic in a `gui_modules` file?** Move it to `ToolController`, a dedicated logic manager, or a tool interface.
3. **Does this new interface inherit from `BaseCommModule`?** Ensure `register_cli_methods` and `perform_heartbeat_check` are fully implemented.
4. **Are TCP strings properly terminated?** Ensure `\n` is appended to all socket transmissions, as `_read_data` buffers until a newline is detected.

### Anti-Patterns to Avoid

* **Hardcoding Tool Logic in the Server**: The main server and orchestrator must remain agnostic. Never hardcode client-specific parse logic in `server_interface.py` or `main_window.py`.
* **Mishandling TCP Fragmentation**: Assuming `socket.readAll()` contains exactly one complete message. The framework uses a buffer to handle fragmented payloads. Modifying this to blind reads will break communication.
* **Blocking the UI Thread**: Long-running tasks (like LVS generation) must use `QProcess` (as seen in `BaseCommModule`) or `QThread` and report status via signals. Do not use `time.sleep()` or blocking OS calls in the main thread.