# Report what the platform is running on

Effects:

- `GET /status` gives the version, the start time and the database
- `GET /status/system` gives the hardware, drivers, library versions and
  model settings that a result depends on
- `GET /status/workers` gives the running workers and the models they
  hold
- `marigold platform status` prints them below the containers

Change: feat
Audience: users
