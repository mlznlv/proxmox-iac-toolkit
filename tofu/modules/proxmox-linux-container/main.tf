# One unprivileged Debian LXC container created from a consumer-supplied
# template. Provider configuration and state remain consumer-owned.

resource "proxmox_virtual_environment_container" "this" {
  node_name     = var.node_name
  vm_id         = var.container_id
  unprivileged  = true
  start_on_boot = true

  # Declared so provider upgrades do not change behavior. Destroy removes the
  # container only: no purge from backup, replication or HA configuration, and
  # no removal of unreferenced disks. A node change replaces the container.
  purge_on_destroy                     = false
  delete_unreferenced_disks_on_destroy = false
  migrate                              = false

  features {
    nesting = var.nesting_enabled
  }

  cpu {
    cores = var.cpu_cores
  }

  memory {
    dedicated = var.memory_mib
  }

  disk {
    datastore_id = var.datastore_id
    size         = var.root_filesystem_size_gb
    # The Proxmox default, which applies to a new container. An existing
    # container keeps its own setting; see ignore_changes below.
    replicate = true
  }

  network_interface {
    name   = "veth0"
    bridge = var.network_bridge
  }

  initialization {
    hostname = var.name

    ip_config {
      ipv4 {
        address = var.ipv4_address_cidr
        gateway = var.ipv4_gateway
      }
    }

    # Both are declared because Proxmox falls back to the node for each one
    # separately: name servers alone would still let the node's search domain
    # into the container.
    dns {
      domain  = var.dns_search_domain
      servers = var.dns_servers
    }

    # Trimmed, because that is the form the input rule checks: a key read
    # from a file usually ends in a newline.
    user_account {
      keys = [for key in var.ssh_public_keys : trimspace(key)]
    }
  }

  operating_system {
    template_file_id = var.template_file_id
    type             = "debian"
  }

  lifecycle {
    # The provider treats bootstrap-key changes as replacement-forcing. Keys
    # are creation-time bootstrap only here; continuing key ownership belongs
    # to guest configuration.
    #
    # Replication is ignored because an existing container's setting is whatever
    # Proxmox holds: provider v0.111.1 left it unset, which means enabled, on
    # create and sent disabled with a root filesystem resize.
    ignore_changes = [
      initialization[0].user_account[0].keys,
      disk[0].replicate,
    ]
  }
}
