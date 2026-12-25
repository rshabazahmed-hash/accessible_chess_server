ACCESSIBLE CHESS SERVER - RENDER DEPLOYMENT

This archive contains only the cloud server files.

DEPLOY
1. Create a new GitHub repository, for example accessible-chess-server.
2. Extract this ZIP and upload the files directly into the repository root:
   online_server.py
   requirements-server.txt
   Dockerfile
   render.yaml
   .dockerignore
3. In Render, choose New -> Blueprint and connect that GitHub repository.
4. Review the service named accessible-chess-server and deploy it.
5. When deployment succeeds, copy the service's actual public URL, for example:
   https://YOUR-SERVICE-NAME.onrender.com
6. Test the base URL in a browser. It should return JSON showing status online.
7. The WebSocket URL is the same hostname with wss:// and /ws:
   wss://YOUR-SERVICE-NAME.onrender.com/ws

IMPORTANT
- Do not use the example hostname literally.
- This ZIP does not deploy itself and does not contain a live server URL.
- After deployment, the desktop application's server_config.py must be
  configured with the actual wss:// URL, and the Windows application must
  be rebuilt/repackaged.
- Free hosting may sleep after inactivity. Check current provider pricing,
  limits, and availability before relying on it for always-on play.
