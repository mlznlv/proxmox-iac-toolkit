# Contract evidence for the module's default behaviour.
#
# The provider is mocked, so these runs need no Proxmox endpoint, credential,
# or network access and create nothing. They prove what the module asks the
# provider for and what it publishes as outputs. They prove nothing about a
# live Proxmox VE, a clone, cloud-init, SSH, a guest agent, or a destroy.

# Every value below is fictional or reserved for documentation. The SSH key is
# a throwaway public key generated for these fixtures; nothing holds its
# private half.

mock_provider "proxmox" {}

variables {
  name              = "fictional-vm"
  node_name         = "fictional-node"
  template_id       = 9000
  datastore_id      = "fictional-datastore"
  cpu_cores         = 2
  memory_mib        = 2048
  network_bridge    = "vmbr0"
  ipv4_address_cidr = "192.0.2.10/24"
  ipv4_gateway      = "192.0.2.1"
  dns_servers       = ["192.0.2.53", "192.0.2.54"]
  dns_search_domain = "example.invalid"
  username          = "fictional"
  ssh_public_keys   = ["ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIKu7iWiqXXbTjQ5L37P+Vj0mDlDWxowFsZGNXHHLWv91 fictional@example.invalid"]
}

run "one_full_clone_of_the_declared_template" {
  command = plan

  assert {
    condition     = proxmox_virtual_environment_vm.this.clone[0].vm_id == 9000
    error_message = "The VM must be cloned from the declared template_id."
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.clone[0].full
    error_message = "The clone must be a full clone, so the VM does not depend on the template."
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.clone[0].datastore_id == "fictional-datastore"
    error_message = "The clone must land on the declared datastore."
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.name == "fictional-vm"
    error_message = "The VM must carry the declared name."
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.node_name == "fictional-node"
    error_message = "The VM must be created on the declared node."
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.cpu[0].cores == 2
    error_message = "The VM must be sized with the declared number of CPU cores."
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.memory[0].dedicated == 2048
    error_message = "The VM must be sized with the declared dedicated memory."
  }

  assert {
    condition     = length(proxmox_virtual_environment_vm.this.network_device) == 1
    error_message = "Without additional attachments, the module attaches exactly one network device."
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].bridge == "vmbr0"
    error_message = "The network device must be attached to the declared bridge."
  }
}

run "static_addressing_and_bootstrap_access" {
  command = plan

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].ip_config[0].ipv4[0].address == "192.0.2.10/24"
    error_message = "Addressing must be the declared static IPv4 CIDR rather than DHCP."
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].ip_config[0].ipv4[0].gateway == "192.0.2.1"
    error_message = "The declared IPv4 gateway must reach cloud-init."
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].dns[0].servers == tolist(["192.0.2.53", "192.0.2.54"])
    error_message = "The declared DNS servers must reach cloud-init in the declared order."
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].dns[0].domain == "example.invalid"
    error_message = "The declared DNS search domain must reach cloud-init."
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].user_account[0].username == "fictional"
    error_message = "The bootstrap account must use the declared username."
  }

  assert {
    condition     = length(proxmox_virtual_environment_vm.this.initialization[0].user_account[0].keys) == 1
    error_message = "The declared SSH public keys must reach the bootstrap account."
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].datastore_id == "fictional-datastore"
    error_message = "The cloud-init drive must land on the declared datastore."
  }
}

run "the_guest_agent_channel_is_attached_by_default" {
  command = plan

  assert {
    condition     = proxmox_virtual_environment_vm.this.agent[0].enabled == true
    error_message = "The guest-agent channel must be attached at creation, so the guest's service has the device it binds to."
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.agent[0].wait_for_ip[0].disabled == true
    error_message = "The provider must never wait for an agent-reported address, whatever the channel setting is."
  }
}

run "destroy_stops_the_vm_by_default" {
  command = plan

  assert {
    condition     = proxmox_virtual_environment_vm.this.stop_on_destroy == true
    error_message = "stop_on_destroy must default to true, so destroy does not depend on guest shutdown."
  }
}

run "the_network_device_is_untagged_by_default" {
  command = plan

  # The mock applies no provider defaults, so an unset tag plans as null here.
  # The real provider plans the same unset tag as its untagged default.
  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].vlan_id == null
    error_message = "With no network_vlan_id, the network device's tag must be left unset, so the device stays untagged."
  }

  assert {
    condition     = length(proxmox_virtual_environment_vm.this.network_device) == 1
    error_message = "Leaving the device untagged must still attach exactly one network device."
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].enabled != false && proxmox_virtual_environment_vm.this.network_device[0].disconnected != true
    error_message = "An untagged device must not be disabled or disconnected."
  }
}

run "only_the_primary_attachment_exists_by_default" {
  command = plan

  assert {
    condition     = length(proxmox_virtual_environment_vm.this.network_device) == 1
    error_message = "With no additional_network_attachments, the VM must have only the primary network device."
  }

  assert {
    condition     = length(proxmox_virtual_environment_vm.this.initialization[0].ip_config) == 1
    error_message = "With no additional_network_attachments, only the primary attachment may declare a cloud-init IP configuration."
  }

  assert {
    condition     = length(output.mac_addresses) == 1
    error_message = "With no additional_network_attachments, mac_addresses must report only the primary attachment."
  }
}

run "ipv6_is_absent_by_default" {
  command = plan

  # The mock applies no provider defaults, so an undeclared block is an empty
  # list here. The real provider plans the same absence as its empty default.
  assert {
    condition     = length(proxmox_virtual_environment_vm.this.initialization[0].ip_config[0].ipv6) == 0
    error_message = "With no ipv6_address_cidr, the IP configuration must declare no IPv6 block."
  }

  assert {
    condition     = length(proxmox_virtual_environment_vm.this.initialization[0].ip_config) == 1
    error_message = "Leaving IPv6 out must still declare exactly one IP configuration."
  }
}

run "connection_output_is_derived_from_the_declared_values" {
  command = plan

  assert {
    condition     = output.connection.host == "192.0.2.10"
    error_message = "connection.host must be the declared IPv4 address without its prefix length."
  }

  assert {
    condition     = output.connection.user == "fictional"
    error_message = "connection.user must be the bootstrap username."
  }

  assert {
    condition     = output.connection.port == 22
    error_message = "connection.port must default to 22."
  }
}

run "static_is_the_default_ipv4_mode" {
  command = plan

  assert {
    condition     = length(proxmox_virtual_environment_vm.this.initialization[0].ip_config) == 1
    error_message = "The module must declare exactly one IP configuration, the primary attachment's."
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.initialization[0].ip_config[0].ipv4[0].address == "192.0.2.10/24" && proxmox_virtual_environment_vm.this.initialization[0].ip_config[0].ipv4[0].gateway == "192.0.2.1"
    error_message = "Without an ipv4_mode, the primary attachment must keep the declared static address and gateway."
  }

  assert {
    condition     = output.connection.host == "192.0.2.10"
    error_message = "Without a connection_host, connection.host must stay the declared static address."
  }
}

run "the_primary_mac_address_is_left_to_proxmox_by_default" {
  command = plan

  # The mock applies no provider defaults, so an unset MAC address plans as
  # null here. The real provider leaves it for Proxmox to assign.
  assert {
    condition     = proxmox_virtual_environment_vm.this.network_device[0].mac_address == null
    error_message = "With no network_mac_address, the primary network device's MAC address must be left unset."
  }
}

run "an_omitted_cpu_type_is_left_to_the_provider_default" {
  command = plan

  assert {
    condition     = var.cpu_type == null
    error_message = "cpu_type must default to null so existing consumers keep the provider default."
  }

  assert {
    condition     = proxmox_virtual_environment_vm.this.cpu[0].type == null
    error_message = "An omitted cpu_type must not be sent to the provider."
  }
}
