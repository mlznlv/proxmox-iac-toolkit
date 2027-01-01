# ADR 0023: Leave the preparation of VM templates with the consumer

## Status

Proposed

## Context

`proxmox-linux-vm` makes a full clone of a template that the consumer supplies. Its [README](../../tofu/modules/proxmox-linux-vm/README.md#limitations-and-validation) excludes acquiring that template. [#158](https://github.com/mlznlv/proxmox-iac-toolkit/issues/158) asks whether preparing a reusable template from an image warrants a separate component, a documented composition, or continued consumer ownership. It requires a second use case with compatible semantics before a shared implementation is proposed.

**The public repository shows no second use case.** Its files and commit history at `0c9c92b` contain no module, example, test or documented procedure that downloads a VM image, imports one or converts a VM to a template. The modules and the example take an existing template as an input. #158 counts at most as the first use case, and it names no logic that is already repeated.

This decision operates within [ADR 0001](0001-public-toolkit-private-deployment-boundary.md), [ADR 0002](0002-lifecycle-orchestration-ownership.md), [ADR 0004](0004-local-validation-task-ci-security-boundary.md), [ADR 0017](0017-guest-distribution-extension-and-qualification.md) and [ADR 0018](0018-isolated-live-validation-path.md).

Statements about the provider come from the documentation and source of `bpg/proxmox` v0.125.2, the build the VM module locks. Those about Proxmox VE come from its documentation at a fixed commit, and those about OpenTofu from its v1.13 documentation. All were read on 2027-01-01. Nothing was run. [Not checked](#not-checked) lists what this leaves open.

### The two lifecycles

| | Persistent full clone, supported today | Image to powered-off template, not supported |
| --- | --- | --- |
| **Inputs** | An existing template on the target node, and the VM's storage, sizing, network, DNS and bootstrap access | An image and its checksum, storage that accepts it, an identifier and the hardware. Temporary initialization adds an account, a key, a network and the guest changes |
| **Outputs** | A VM for continued use, with its identifier, name, MAC addresses and `connection` | A template identifier. There is no running guest and nothing to connect to |
| **Ownership** | The module declares the VM. It chooses the storage for the cloned disks, but it [inherits their layout from the template and does not manage them](../../tofu/modules/proxmox-linux-vm/main.tf). The consumer owns the template, the state and the continuing guest configuration | The consumer owns everything: the image file, unless someone else supplies it, the temporary VM, its temporary inputs and the template. The temporary VM and the template are one object with one identifier, so they cannot have two owners |
| **Immutability** | The VM is mutable, and supported changes happen in place. A full clone is [independent of its original][pve-clone]. A changed `template_id` [replaces the VM and its disks](../../tofu/modules/proxmox-linux-vm/README.md#lifecycle) | Proxmox VE calls a template [read-only and does not start it][pve-template]. New content therefore needs a new template, under a new identifier as long as the old one is kept |
| **State ownership begins** | When the clone is created. The template is only a number to the module and never enters its state | Separately for two objects. **Image file:** when its own resource creates it, before any VM exists. A file supplied from outside is never managed by this state: the VM only names its identifier. **VM and template:** when the VM is created. It enters as an ordinary VM and becomes the template under the same address |
| **State ownership ends** | When the VM is destroyed. The inherited disks are destroyed with it, although the module does not declare them. The template stays | Again separately. **Image file:** when its own resource is destroyed. Destroying only the template does not do that, and neither does a failure before the conversion, so a managed file can outlast both. A file supplied from outside stays with its owner. **VM and template:** when the template is destroyed, or the VM if it was never converted. Full clones do not prevent that, but Proxmox VE [refuses to delete a template while linked clones exist][pve-linked] |

### What makes the second lifecycle different

- **Initialization does not fit into one apply.** A VM created with `template = true` is [converted right after creation][create-convert] and [not started][create-start]. A temporary initialization therefore needs a first apply that starts the VM, work and cleanup in the guest, and a second apply that converts it. One declaration holds one desired state, so OpenTofu does not express this order. Under ADR 0002, a script that starts, cleans and converts on its own would be a competing lifecycle owner.
- **Conversion is one-way.** Changing `template` from `false` to `true` [stops the VM and converts it in place][update-convert]. The provider [does not support the way back][vm-template].
- **A new image does not always mean a new template.** Changes to a disk's `import_from` after creation are [ignored][import-from], so an apply can succeed while the template still holds the old image. A changed `file_id`, the input [documented for compressed images][disk-docs], [forces replacement][file-id] instead.
- **The image file can change on its own.** `proxmox_download_file` takes an [optional checksum][download]. By default, its `overwrite` setting replaces the file when its size in the datastore or at the URL changes. The older name, `proxmox_virtual_environment_download_file`, is [deprecated][download-old].
- **Without initialization, little is left to share.** Importing an image and converting it at creation takes a few provider resources. A module would mostly pass their inputs through.

### The three ways

| | Effort for the consumer | Maintenance for the Toolkit | Testable without a credential |
| --- | --- | --- | --- |
| **Consumer ownership** | Highest: each consumer chooses the image and the tool, and handles cleanup, conversion and renewal | None beyond the template contract in the module README | Nothing new. The VM module's tests keep covering the use of a template |
| **Documented composition** | High: each consumer still builds and tests the sequence, with a list of steps to follow | Low to medium: the text has to follow the provider and Proxmox VE | Links, wording and the syntax of fragments. Not that the sequence works |
| **Separate component** | Lowest for the declarations. The guest work between two applies, the image choice and the renewal remain | Highest: interface, tests, provider upgrades, and responsibility for code that handles temporary access and deletes images and templates | Declarations and rejected inputs. Not cleanup, conversion or recovery, which are the risky parts |

## Decision

**Continued consumer ownership.** The Toolkit adds neither a component nor a documented composition for preparing VM templates. Its boundary stays the template contract of `proxmox-linux-vm`, whose input is the identifier of an existing template. The reasons, in order:

1. There is no second use case with compatible semantics, so the condition in #158 for a shared implementation is not met.
2. The parts that go wrong are the temporary access left behind, the half-finished conversion and the deletion of an image or template that is still needed. Credential-free validation cannot show that a shared implementation handles them.
3. The part that could be shared and tested today is small, and the consumer can already write it with the provider.

This record authorizes no implementation and no live validation.

**What reopens the question.** A second public, sanitized use case in an Architecture issue that agrees with the first on all of these points: the source of the image, whether the guest is initialized, what is removed before conversion, who owns the image file and the template, and how a template is renewed and retired. Two consumers who each need some template do not meet this. The question then gets a new record, and an accepted one leads to its own issue for the smallest next step.

### Tests a later implementation would need

All of them use fictional values. None exists, and this record adds none.

| Test | What mocks can show | What needs isolated runtime evidence |
| --- | --- | --- |
| Image integrity | A checksum is required and reaches the provider unchanged | An image that does not match is refused, and no template is made from it |
| Identifier conflicts | Conflicts between declared inputs are rejected | An identifier already in use is refused, and the object that holds it is unchanged |
| Removal of temporary inputs | The final declaration contains none of them | The account, key, network and cloud-init data are gone from the VM's configuration, the storage and the guest |
| Incomplete cleanup | Only that a modeled leftover blocks the conversion | A real leftover is found, and the VM is not converted |
| Interrupted conversion | Nothing: a mock has no half-finished state | The result is recognized as incomplete and is never offered as a template |
| Retry | Nothing: a mock has nothing to clean up | After an interruption, cleanup is confirmed first. Then a fresh run succeeds, without a duplicate and without deleting an object it did not create |
| Second unchanged run | Only that the declarations are stable | After a real read-back, the plan proposes no change |

The retry is a new run, not a second apply on the remains. ADR 0018 does not allow a failed apply to be repeated in place.

Runtime evidence can come only from the path in ADR 0018, which is not implemented. Its first catalog covers only the existing components, and its templates are read-only to a run, so these scenarios would need acceptance first. Downloading an image through the provider also needs the [`Sys.Modify` privilege][download], while ADR 0018 grants no write privilege on a node's system configuration. Such a scenario would need a new ADR, or an image that the operator provides.

### Adoption and rollback

This applies only if a later record accepts an implementation. Until then, a consumer has nothing to migrate.

1. **One owner per object.** Before the change, the consumer names one owner for the image file, the temporary VM with its later template, the temporary inputs, and each clone. Local logic for an object ends when the Toolkit's component takes it over. The two never manage it at the same time.
2. **Explicit address mapping.** Where a resource address changes, a [`moved` block][moved] records the old and the new one. Without it, OpenTofu plans to destroy the object and create another. An object that is in another state, or in none, is not a pure refactor and needs its own tested procedure.
3. **A no-change preview.** A pure refactor shows moved addresses and no resource change. A new image or a changed setting is a separate, later step.
4. **A tested rollback.** The consumer returns to the earlier revision and maps the addresses back with a reverse `moved` block, because the earlier revision alone would plan to destroy and create. The way there and back is tested on fictional fixtures before use, and the preview after the rollback also shows no change. A rollback covers addresses only. It does not undo a conversion, and it restores no deleted image, template or VM.

**Reasons to stop:** the plan shows a replacement or a deletion that was not planned, or there is an ownership conflict: an object has two owners or none. The consumer then does not apply and returns to the earlier revision. For example, pointing the `template_id` of existing VMs at a new template plans the replacement of each of those VMs and its disks. A new template is for new VMs, unless the replacement is intended and the data is safe.

## Consequences

If the record is accepted:

- Consumers keep the choice of image, tool and renewal, and each of them repeats the work and its risks. A correction by one does not reach the others.
- The Toolkit takes on no image source, no temporary credential and no code that deletes templates.
- The interface of the VM module, its compatibility statements and the order of #104 do not change.
- A later proposal finds its entry condition, its tests and its reasons to stop here.

Until then nothing changes either: no component, interface, dependency or compatibility claim.

## Alternatives considered

- **A documented composition:** not recommended now. It would publish a sequence that the Toolkit has not tested, for a need that nobody has shown twice. It is the sensible fallback if the maintainer rejects this record.
- **A separate component:** not recommended. It fails the condition of a second use case, and its risky parts have no evidence path today.
- **An image input for `proxmox-linux-vm`:** rejected. The module owns a VM for continued use. A template has other outputs, another end of life and no connection, and #158 excludes changes to the module.

## Not checked

- No command was run, and no image, VM or template was created, with a mock or for real.
- The state and the objects that remain after an interrupted download, creation or conversion.
- Whether removing the temporary inputs from the declaration also removes them from the VM's configuration and the cloud-init drive.
- How a guest's identity is removed before conversion, such as SSH host keys, the machine ID and cloud-init's own records.
- What the provider reads back after an existing template is imported into state, and whether the next plan is empty.
- Differences between storage types in import, conversion and the protection of linked clones.
- How Proxmox VE itself verifies a checksum. This record relies on the provider's documentation.
- Other tools that build images, and the needs of consumers that are not recorded in the repository's files and history. Other issues and discussions were not searched.

## Sources

- `bpg/proxmox` v0.125.2, commit `531bba1`: [VM documentation][vm-template] with its [disk inputs][disk-docs], [download-file documentation][download], [VM source][create-convert], [disk schema][import-from]
- Proxmox VE documentation, commit `a253d3b`: [copies and clones][pve-clone], [virtual machine templates][pve-template]
- OpenTofu v1.13 documentation: [refactoring][moved]

[create-convert]: https://github.com/bpg/terraform-provider-proxmox/blob/531bba1d79ba5a0b3c88aed9f90c2504b81b4848/proxmoxtf/resource/vm/vm.go#L3513-L3521
[create-start]: https://github.com/bpg/terraform-provider-proxmox/blob/531bba1d79ba5a0b3c88aed9f90c2504b81b4848/proxmoxtf/resource/vm/vm.go#L3526-L3533
[update-convert]: https://github.com/bpg/terraform-provider-proxmox/blob/531bba1d79ba5a0b3c88aed9f90c2504b81b4848/proxmoxtf/resource/vm/vm.go#L7119-L7151
[vm-template]: https://github.com/bpg/terraform-provider-proxmox/blob/531bba1d79ba5a0b3c88aed9f90c2504b81b4848/docs/resources/virtual_environment_vm.md?plain=1#L575-L578
[disk-docs]: https://github.com/bpg/terraform-provider-proxmox/blob/531bba1d79ba5a0b3c88aed9f90c2504b81b4848/docs/resources/virtual_environment_vm.md?plain=1#L277-L287
[import-from]: https://github.com/bpg/terraform-provider-proxmox/blob/531bba1d79ba5a0b3c88aed9f90c2504b81b4848/proxmoxtf/resource/vm/disk/schema.go#L145-L153
[file-id]: https://github.com/bpg/terraform-provider-proxmox/blob/531bba1d79ba5a0b3c88aed9f90c2504b81b4848/proxmoxtf/resource/vm/disk/schema.go#L137-L144
[download]: https://github.com/bpg/terraform-provider-proxmox/blob/531bba1d79ba5a0b3c88aed9f90c2504b81b4848/docs/resources/download_file.md
[download-old]: https://github.com/bpg/terraform-provider-proxmox/blob/531bba1d79ba5a0b3c88aed9f90c2504b81b4848/docs/resources/virtual_environment_download_file.md
[pve-clone]: https://github.com/proxmox/pve-docs/blob/a253d3b3f2488a87286ff0e4b444b75ef9c2a970/qm.adoc?plain=1#L1914-L1917
[pve-linked]: https://github.com/proxmox/pve-docs/blob/a253d3b3f2488a87286ff0e4b444b75ef9c2a970/qm.adoc?plain=1#L1953-L1954
[pve-template]: https://github.com/proxmox/pve-docs/blob/a253d3b3f2488a87286ff0e4b444b75ef9c2a970/qm.adoc?plain=1#L1970-L1979
[moved]: https://opentofu.org/docs/v1.13/language/modules/develop/refactoring/
