# Proxmox IaC Toolkit

Use reusable OpenTofu modules to create Linux VMs and unprivileged containers
on Proxmox VE. Install the QEMU guest agent inside a VM with the Ansible role.

[Consumer guide](docs/using.md) · [Example project](examples/separate-consumer-repository/README.md) · [Compatibility](docs/compatibility.md) · [Contributing](CONTRIBUTING.md)

![Pin one toolkit revision, review the infrastructure plan and apply from your own repository.](docs/overview.svg)

> [!NOTE]
> **Early pre-release.** Check the [compatibility evidence](docs/compatibility.md)
> for your target before choosing a component.

## Quick start

1. **Pin a revision.** Record the full commit SHA in your deployment repository
   and use [one checkout](docs/using.md) for both OpenTofu and Ansible.
2. **Prepare the plan.** Adapt the [fictional consumer example](examples/separate-consumer-repository/README.md).
   Keep inventory, credentials, provider configuration and state in your own environment.
3. **Review and apply.** Check the proposed changes before applying them.
   Configure the guest separately when your deployment requires it.

## Components

| Component | Purpose |
| --- | --- |
| [Linux VM](tofu/modules/proxmox-linux-vm/README.md) | Full clone of a cloud-init template; static/DHCP IPv4, optional static IPv6, additional attachments and a required DNS search domain |
| [Linux container](tofu/modules/proxmox-linux-container/README.md) | Unprivileged Debian LXC, one static IPv4 interface |
| [QEMU guest agent](ansible/roles/qemu_guest_agent/README.md) | Install and start the agent inside a suitable VM |
| [Pinned packages](ansible/roles/pinned_packages/README.md) | Install exact package versions, keep them held and restart stale services |
| [Separate consumer repository](examples/separate-consumer-repository/README.md) | Compose the VM and role from one pinned checkout |

## Guides

| Guide | Purpose |
| --- | --- |
| [Using](docs/using.md) | Consumption, upgrades and troubleshooting |
| [Contributing](CONTRIBUTING.md) | Setup, validation and documentation ownership |
| [Security](SECURITY.md) | Publication safety and reporting |
| [Architecture](docs/architecture.md) | Boundaries, dependencies and ownership |
| [Compatibility](docs/compatibility.md) | Targets and evidence levels |
| [Roadmap](docs/roadmap.md) | Approved milestone plan and current phase |
| [Decisions](docs/decisions/README.md) | Durable decisions and ADR convention |
| [Release policy](docs/release-policy.md) | Release gates, immutability and corrections |
| [Changelog](CHANGELOG.md) | Consumer-visible changes |

Licensed under [Apache 2.0](LICENSE).
