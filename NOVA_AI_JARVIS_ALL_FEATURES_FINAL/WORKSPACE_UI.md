# NOVA Workspace
Native PyQt6 redesign: sidebar navigation, dedicated feature pages, shared neutral theme, integrated inbox and phone controls. Existing command handling, authorization, phone processes and actions are retained. File and app commands return to Assistant. The robot and optional Spline scene live in Appearance only. Closing or switching away from Appearance restores/stops the optional view. Email live checks pause when the Inbox page is hidden, as before.

Run the existing nova_remote_phone_main.py entry point. No npm build is needed for the new primary interface. Optional Spline build remains separate. No new Python dependencies for the workspace itself.

Manual checks: launch, switch every page, ask a question, file search, app launch, inbox load, selected email reply review (do not send during smoke test), phone connect/disconnect with authorized device, region selection, voice, system controls, and appearance restore. Windows UI and live services require local verification.
