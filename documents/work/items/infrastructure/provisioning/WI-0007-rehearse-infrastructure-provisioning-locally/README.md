---
status: in-progress
---

# Rehearse infrastructure provisioning locally (WI-0007)

Catch provisioning mistakes on the workstation before using the
same configuration and provisioning steps on real hardware.

**Awaiting the owner’s decision.** We agreed to design the lab
now and grow it alongside provisioning. The [first RouterOS
rehearsal][design] is a proposal. No lab has been built or run.

<details open>
<summary><strong>Contents</strong></summary>

- [What would the first run prove?](#what-would-the-first-run-prove)
- [Next decision](#next-decision)
- [Beyond RouterOS](#beyond-routeros)

</details>

## What would the first run prove?

On a Linux workstation, provision one isolated RouterOS VM on
KVM with synthetic inputs. Check login through port 3, traffic
between the virtual cables and whether repeating provisioning
changes anything. [Acceptance checks][checks] include cleanup
if the launcher dies.

A pass would cover virtual switching and gateway access.
Physical cabling, Wi-Fi, firewall rules, NAT, DHCP, DNS and
[full recovery][recovery] remain outside this rehearsal.

## Next decision

The owner can approve the [first offline change][changes] to
separate hardware settings from network policy, or request a
design revision. Live changes and production tests each need
explicit approval.

The owner deferred the [port 4 policy decision][observation]
until there is lab evidence. [WI-0004][network] still owns
the network policy.

## Beyond RouterOS

These are possible follow-up experiments.

1. Replace the server stand-in on port 4 with Proxmox on KVM.
   Use the intended installation process and provision one
   genuine nested VM.
2. Run Talos Linux directly on KVM. Then provision a worker
   through the nested Proxmox host. Change only placement,
   resources and connectivity. Can it join the same control
   plane and run the same workload? Keep the identity VM
   independent of worker placement.
3. Assess isolation and data removal separately before
   considering any local restore from a private backup.
   Keep private data out of CI.

[design]: router-os.md
[checks]: router-os.md#acceptance-checks
[changes]: router-os.md#proposed-pull-requests
[observation]: router-os.md#tagged-vlan-99-entering-port-4
[network]: ../../network/WI-0004-rebuild-the-home-network/README.md
[recovery]:
  ../../network/WI-0004-rebuild-the-home-network/recovery.md#prove-the-rebuild
