# The content hash includes the model type

Effects:

- one model under two types, sent the same body, gives two outputs
- every `message_id` changes, so outputs stored before are not found
  again

Depends: none
Change: fix
Audience: users
