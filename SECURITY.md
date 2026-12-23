# Security

Please report a vulnerability privately with GitHub's **Security → Report a vulnerability**, not in an issue.

Know before you deploy:

- nabz is new and nobody outside the project has audited it. Blood itself is pre-alpha, and its authors say its cryptography is unaudited. The core uses that cryptography for one thing: checking Twilio's HMAC-SHA1 signatures. `nabz.live` also trusts Blood's TLS with your Gemini key and your callers' voices on the way to Google.
- Without `auth_token` the server answers anybody who can reach it. It listens on 127.0.0.1 only.
- With an AI agent, the caller's voice goes to Google. Tell callers they are speaking to an AI and where their words go. Give the model only tools you would let any caller use: a caller can talk it into things.
- The server does not speak TLS. Put a proxy or tunnel with HTTPS in front.
- `Heard` gives your agent recordings of people's voices. Tell callers, and keep only what you need.
