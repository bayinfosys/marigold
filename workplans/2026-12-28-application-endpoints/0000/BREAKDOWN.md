# Breakdown

1. core/instances.py: `Endpoint`, with its validators. It is in core
   because the API reads it too, from 0001 on.
2. cli/application_config.py: `EndpointSection`, an `Endpoint` that
   forbids unknown keys, as `ApplicationSection.endpoint`.
3. docs/building.md: the key in the table, and an Endpoint section.
