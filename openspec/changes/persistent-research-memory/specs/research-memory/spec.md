# Research Memory

## ADDED Requirements

### Requirement: Durable scoped research memory
The system SHALL optionally retain independently validated analytical results and checked historical hypothesis hints across API restarts, with bounded retention and scope isolation.

#### Scenario: Restore matching analysis
- **WHEN** the same conversation reattaches matching dataset contents and selects the same analysis scope
- **THEN** validated results may be reused and revalidated in the current execution.

#### Scenario: Different dataset scope
- **WHEN** the conversation, dataset contents or worksheet differ
- **THEN** prior results must not be reused in that scope.

### Requirement: Historical artifact restoration
The system SHALL retain bounded recent local chat artifacts and timeline without marking restored snapshots as newly validated.

#### Scenario: Reopen chat
- **WHEN** a browser reloads with saved local chat history
- **THEN** historical artifacts remain readable and continuing requires reattaching the matching files.

### Requirement: Scoped memory deletion
The system SHALL support removing the selected conversation's stored research memory without affecting other conversations.

#### Scenario: Delete chat
- **WHEN** the user deletes a chat with an opaque conversation ID
- **THEN** the matching local server cache is removed before the UI removes the chat.
