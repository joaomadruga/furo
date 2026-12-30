# Groups

nino hosts group conversations from a WhatsApp number linked like WhatsApp Web with [Baileys](https://github.com/WhiskeySockets/Baileys).

**This is not an official API.** Meta's own group API needs an Official Business Account, so this is a workaround that goes against WhatsApp's terms:
the number can be banned at any time. Use a number that belongs to nino, never your own. It can be the same one that Kapso uses (coexistence), but then a ban stops the private chats too.

1. `npm ci && npm run pair`, then read the QR code with the dedicated phone (Linked devices).
2. Set `GROUPS_SECRET` in `.env` (`openssl rand -hex 32`).
3. Move `data/groups` to the Sprite, in `~/furo/data/groups`, and deploy. The folder gives full access to the account: treat it as a password,
   and never run the same session in two places.

The bridge only reads the groups it created. `nino start-group "space exploration" PHONE PHONE` invites readers to a new one.
