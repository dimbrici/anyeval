# shipdesk

Small order-desk toolkit: an API client, a CLI and a background worker that
all talk to the (fake, in-memory) fulfilment backend.

    python -m shipdesk.cli fetch 1001
    python -m shipdesk.cli list --status open
