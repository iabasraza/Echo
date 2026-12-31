# Echo frontend

React 19, TypeScript and Vite. The dev server forwards API requests to the backend on
port 8001. See the [main README](../README.md) for setup.

| File | Purpose |
| --- | --- |
| `src/App.tsx` | Profiles and the access token prompt |
| `src/Workspace.tsx` | The chat, saved chats and related messages |
| `src/ChatSetup.tsx` | Setup steps: upload, person, chat |
| `src/ImportPanel.tsx` | Choosing a file or an earlier import |
| `src/PeoplePanel.tsx` | Choosing who to talk to |
| `src/Preparation.tsx` | Progress while the history is prepared |
| `src/History.tsx` | Reading and searching the imported chat |
| `src/api.ts` | Typed API requests |

```sh
npm run dev      # develop
npm test         # tests
npm run build    # type check and production build
npm run format   # format the source
```
