# One Proxmox Linux VM, full-cloned from a consumer-supplied cloud-init
# template.
#
# The provider is required in versions.tf and configured by the consumer: this
# module declares no provider block and no backend, so a root module keeps
# ownership of endpoints, credentials, and state.

locals {
  # Cloud-init IP configurations are positional like the devices, so an
  # addressless attachment before an addressed one keeps its index with an
  # empty entry. None is declared after the last addressed slot: the provider
  # reads configurations back only up to the last one Proxmox holds, so a
  # trailing empty entry would never match its state.
  additional_ip_config_count = max(0, [
    for index, attachment in var.additional_network_attachments : index + 1
    if attachment.ipv4_address_cidr != null
  ]...)

  # Each declared IPv4 address without its prefix length, in canonical form,
  # so that one address declared with two prefixes is still one address. A
  # primary attachment in DHCP mode declares none.
  declared_ipv4_addresses = [
    for cidr in concat(
      var.ipv4_address_cidr == null ? [] : [var.ipv4_address_cidr],
      [for attachment in var.additional_network_attachments : attachment.ipv4_address_cidr if attachment.ipv4_address_cidr != null],
    ) : cidrhost("${split("/", cidr)[0]}/32", 0)
  ]

  # Every declared MAC address, the primary's first. An address Proxmox
  # assigns is unknown here, so nothing is claimed about it.
  declared_mac_addresses = concat(
    var.network_mac_address == null ? [] : [var.network_mac_address],
    [for attachment in var.additional_network_attachments : attachment.mac_address if try(attachment.mac_address != null, false)],
  )
}

resource "proxmox_virtual_environment_vm" "this" {
  name      = var.name
  vm_id     = var.vm_id
  node_name = var.node_name

  # A full clone copies the template's disks instead of referencing them, so
  # the created VM does not depend on the template's continued existence. The
  # disk layout is inherited from the template; this module does not manage
  # disks. The source template must already be on var.node_name, because the
  # module does not expose the provider's cross-node clone argument.
  clone {
    vm_id        = var.template_id
    datastore_id = var.datastore_id
    full         = true
  }

  # The channel is attached at creation, because Proxmox only adds the
  # org.qemu.guest_agent.0 device when this is enabled, and a guest whose
  # qemu-guest-agent service is bound to that device cannot start it before the
  # device exists. Installing the agent itself belongs to Ansible.
  #
  # Waiting is disabled unconditionally rather than exposed: an attached
  # channel with no agent behind it is inert, but a provider that waits for one
  # would block every apply and refresh until its timeout expired. Addressing
  # is the declared configuration, never an agent-reported address.
  agent {
    enabled = var.guest_agent_enabled

    wait_for_ip {
      disabled = true
    }
  }

  # Destroy stops the VM by default rather than asking the guest to shut down,
  # so it does not depend on ACPI, nor on a guest agent that may not be running
  # yet: the channel is attached from creation, but nothing answers on it until
  # the agent is installed. See the README for the trade-off both values carry,
  # and for which side of that line a shutdown falls on.
  stop_on_destroy = var.stop_on_destroy

  cpu {
    cores = var.cpu_cores
    type  = var.cpu_type
  }

  memory {
    dedicated = var.memory_mib
  }

  # A null tag leaves vlan_id unset, which the provider plans as its untagged
  # default. The provider spells that default 0; the module does not accept 0,
  # so null is the one way to say untagged. A null MAC address leaves the
  # choice to Proxmox.
  network_device {
    bridge      = var.network_bridge
    vlan_id     = var.network_vlan_id
    mac_address = var.network_mac_address
  }

  # Additional attachments follow the primary in the declared order, net1
  # onwards. The provider identifies a device only by its position, and deletes
  # any slot beyond the end of this list. A null MAC address leaves the choice
  # to Proxmox.
  dynamic "network_device" {
    for_each = var.additional_network_attachments

    content {
      bridge      = network_device.value.bridge
      vlan_id     = network_device.value.vlan_id
      mac_address = network_device.value.mac_address
    }
  }

  # Bootstrap only. These values give the consumer a way in to the new guest;
  # they do not make this module the continuing owner of guest users,
  # authorized keys, or SSH configuration.
  initialization {
    datastore_id = var.datastore_id

    # DHCP is declared explicitly rather than left out: Proxmox falls back to
    # DHCP for an interface with no IP configuration, but the module keeps the
    # primary configuration declared in both modes. The gateway is null in
    # DHCP mode, so the provider sends none.
    ip_config {
      ipv4 {
        address = var.ipv4_mode == "dhcp" ? "dhcp" : var.ipv4_address_cidr
        gateway = var.ipv4_gateway
      }

      # IPv6 is optional, static, primary-only, and added beside the IPv4
      # configuration rather than in place of it. A null address declares no
      # ipv6 block, which the provider plans as its empty default, so a
      # configuration without IPv6 plans exactly as before. A null gateway is
      # the provider's empty default too, and is never sent to Proxmox.
      dynamic "ipv6" {
        for_each = var.ipv6_address_cidr == null ? [] : [var.ipv6_address_cidr]

        content {
          address = ipv6.value
          gateway = var.ipv6_gateway
        }
      }
    }

    # Only the primary attachment has a gateway, so the guest never receives
    # more than one default route.
    # A for expression rather than slice(), which cannot take a list that is
    # not known until apply.
    dynamic "ip_config" {
      for_each = [
        for index, attachment in var.additional_network_attachments : attachment
        if index < local.additional_ip_config_count
      ]

      content {
        dynamic "ipv4" {
          for_each = ip_config.value.ipv4_address_cidr == null ? [] : [ip_config.value.ipv4_address_cidr]

          content {
            address = ipv4.value
          }
        }
      }
    }

    # The search domain is always declared. Without one, a clone keeps its
    # template's, and Proxmox gives a VM that has none the node's.
    dns {
      domain  = var.dns_search_domain
      servers = var.dns_servers
    }

    # Trimmed, because that is the form the input rule checks. The provider
    # trims only the ends of the joined keys before splitting them on
    # newlines, so sent untrimmed, whitespace before the first key or after
    # the last, or a newline ending any other, such as the one a key read from
    # a file ends in, would read back changed and plan an update on every run.
    user_account {
      username = var.username
      keys     = [for key in var.ssh_public_keys : trimspace(key)]
    }
  }

  # Checks that span more than one input. They fail at plan time, before
  # anything reaches Proxmox.
  lifecycle {
    precondition {
      condition     = length(distinct(local.declared_ipv4_addresses)) == length(local.declared_ipv4_addresses)
      error_message = "Every network attachment must have a different IPv4 address. The primary ipv4_address_cidr and each additional attachment's ipv4_address_cidr are compared without their prefix lengths."
    }

    precondition {
      condition     = length(distinct([for mac in local.declared_mac_addresses : lower(mac)])) == length(local.declared_mac_addresses)
      error_message = "Every declared MAC address must be different. The primary network_mac_address and each additional attachment's mac_address are compared without regard to letter case."
    }

    precondition {
      condition     = var.ipv4_mode != "static" || (var.ipv4_address_cidr != null && var.ipv4_gateway != null)
      error_message = "Static IPv4 addressing, the default ipv4_mode, needs both ipv4_address_cidr and ipv4_gateway."
    }

    precondition {
      condition     = var.ipv4_mode != "dhcp" || (var.ipv4_address_cidr == null && var.ipv4_gateway == null)
      error_message = "With ipv4_mode = \"dhcp\", ipv4_address_cidr and ipv4_gateway must be null: the DHCP service supplies the address, and Proxmox expects no gateway alongside DHCP."
    }

    precondition {
      condition     = var.ipv4_mode != "dhcp" || var.connection_host != null
      error_message = "With ipv4_mode = \"dhcp\", connection_host is required, because the module cannot know the address the DHCP service will grant and never discovers one."
    }

    # The two IPv6 inputs are separate variables, and OpenTofu 1.6, the oldest
    # version this module supports, does not let one variable's validation
    # refer to another. The pairing is checked here instead, still at plan
    # time.
    precondition {
      condition     = var.ipv6_gateway == null || var.ipv6_address_cidr != null
      error_message = "An ipv6_gateway needs an ipv6_address_cidr: Proxmox accepts an IPv6 gateway only alongside an IPv6 address."
    }

    # Proxmox joins the name and the search domain into the guest's fully
    # qualified name. Each is checked by its own validation, and the length of
    # the two together is checked here, for the same reason as the IPv6 pairing
    # above. A null is left to those validations to report.
    precondition {
      condition     = var.name == null || var.dns_search_domain == null ? true : length("${var.name}.${var.dns_search_domain}") <= 253
      error_message = "The name and dns_search_domain together must be at most 253 characters: Proxmox joins them with a dot into the guest's fully qualified name. Shorten the name or the domain."
    }
  }
}
