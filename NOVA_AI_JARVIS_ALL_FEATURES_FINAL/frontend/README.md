# NOVA optional 3D Core

React + TypeScript + Vite, Tailwind CSS v4 and shadcn-compatible layout. The supplied Spline scene is used as a decorative replacement for NOVA's native RobotCore only when the user enables it. No command bridge, personal data, account tokens, or live AI state are exposed.

## Build

Install Node.js (22 LTS or newer supported LTS) and npm. In this directory:

    npm install
    npm run build

To preview in a normal browser:

    npm run dev

To embed in the Python app, install PyQt6-WebEngine in NOVA's existing virtual environment. Start the normal Python launcher and choose TRY 3D CORE. RESTORE CLASSIC CORE returns to native UI. Internet/WebGL support is required for the public external Spline scene. Check the original scene owner's permission before distributing it. The native robot remains the default and the optional visual dependency does not affect other features.

Components: src/components/ui (alias @/components/ui). Global style: src/index.css. Shared utility: src/lib/utils.ts. components.json configures the shadcn CLI; no need to run init again. For new components, use npx shadcn@latest add <name> from this directory, reviewing any changes before committing.

The supplied component was adapted to the existing narrow desktop panel, corrected the Spotlight prop mismatch and event cleanup, added a scene timeout, and fixed CardTitle's ref type. No unrelated stock photos needed. Local loopback serving exposes only the built frontend, not the Python project directory. The scene may require additional verified asset hosts; if blocked, use the classic core and inspect the preview before adjusting the allowlist.
