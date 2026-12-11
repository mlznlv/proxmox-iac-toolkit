# Settings that keep behavior unchanged across the provider upgrade from
# v0.111.1. That build had no destroy or migration options and omitted root
# filesystem replication from a create, which Proxmox treats as enabled.
#
# The provider is mocked, so these runs prove only what the module declares, and
# that no input changes it. The assertions compare against literals by design:
# a mock cannot apply provider defaults or show what a plan would change, so the
# effective-behavior comparison lives in the real-provider plans recorded in
# docs/compatibility.md. Not covered here: upstream changes to ipconfig removal,
# template cloud-init files, taken-ID creation and VM ACPI shutdown.

mock_provider "proxmox" {}

variables {
  name                    = "fictional-container.example.invalid"
  node_name               = "fictional-node"
  template_file_id        = "fictional-storage:vztmpl/debian-13-standard_13.0-1_amd64.tar.zst"
  datastore_id            = "fictional-datastore"
  root_filesystem_size_gb = 16
  cpu_cores               = 2
  memory_mib              = 2048
  network_bridge          = "vmbr0"
  ipv4_address_cidr       = "192.0.2.20/24"
  ipv4_gateway            = "192.0.2.1"
  dns_servers             = ["192.0.2.53", "192.0.2.54"]
  dns_search_domain       = "example.invalid"
  ssh_public_keys         = ["ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIKu7iWiqXXbTjQ5L37P+Vj0mDlDWxowFsZGNXHHLWv91 fictional@example.invalid"]
}

run "destroy_removes_nothing_beyond_the_container" {
  command = plan

  assert {
    condition     = proxmox_virtual_environment_container.this.purge_on_destroy == false
    error_message = "Destroy must not purge the container from backup, replication, or HA configuration."
  }

  assert {
    condition     = proxmox_virtual_environment_container.this.delete_unreferenced_disks_on_destroy == false
    error_message = "Destroy must not delete disks the container configuration does not reference."
  }
}

run "a_node_change_never_migrates" {
  command = plan

  assert {
    condition     = proxmox_virtual_environment_container.this.migrate == false
    error_message = "A node change must stay a replacement, not a migration."
  }
}

run "a_new_root_filesystem_keeps_replication_enabled" {
  command = plan

  assert {
    condition     = proxmox_virtual_environment_container.this.disk[0].replicate == true
    error_message = "A new root filesystem must keep the Proxmox default, replication enabled."
  }
}

run "the_settings_do_not_follow_other_inputs" {
  command = plan

  variables {
    node_name               = "another-fictional-node"
    root_filesystem_size_gb = 32
    datastore_id            = "another-fictional-datastore"
  }

  assert {
    condition = (
      proxmox_virtual_environment_container.this.purge_on_destroy == false &&
      proxmox_virtual_environment_container.this.delete_unreferenced_disks_on_destroy == false &&
      proxmox_virtual_environment_container.this.migrate == false &&
      proxmox_virtual_environment_container.this.disk[0].replicate == true
    )
    error_message = "A node, size or datastore change must not alter the destroy, migration or replication settings."
  }
}
