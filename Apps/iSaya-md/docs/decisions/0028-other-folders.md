# 0028: Other folders

Status: accepted
Date: 2026-12-19

## Context
Markdown files outside the projects and the Code folder could only be seen by naming a folder in a settings file. Among them are files a
person changes often: the agent's own instruction files, and what those take in from elsewhere.

## Decision
- The Tree gets a fifth section, "Other folders", shown only when it has files. Nothing has to be set up and nothing is moved.
- **Agent setup:** the files the agent takes its instructions from. Which ones they are is the adapter's knowledge (isaya-core); for
  Claude Code: CLAUDE.md, what it imports, rules, agents, commands and skills.
- **What an agent wrote elsewhere,** from iSaya Terminal's event log: in a git repo the whole repo, anywhere else only that file.
- Never: hidden folders, AppData, temp folders, the vault, the apps' data, and the rest of the agent's folder.
- The cheat sheets move there from Workspaces. These places are no projects: new files, ideas and sessions do not offer them.

## Reasons and alternatives
- An "Add folder" button: one more thing to understand and to keep up to date, for files the apps already know about.
- Searching the whole computer: slow, and it would show files nobody asked for.
- Showing the folder around a single file: that folder is often Documents or Desktop.

## Consequences
- The agent's setup files can be changed here, by the person only. iSaya Terminal still never writes them.
- Notes in a folder no agent ever touched still need the settings file.
