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

Start at the console of one isolated RouterOS VM on Linux KVM
with synthetic inputs. Check login through port 3 and traffic
between the virtual cables. A second OpenTofu plan should show
no changes to managed resources. Check separately for unexpected
settings and [cleanup after interruptions][checks].

The console bypasses the [RB5009 factory recovery][recovery]
process. Physical cabling, Wi-Fi, firewall rules, NAT, DHCP
and DNS also remain outside this rehearsal.

## Next decision

The [first proposed PR][changes] would make the factory port
names and bridge MAC configurable, keeping the RB5009 defaults.
The owner can approve this offline change independently of the
lab. Live changes and production tests each need explicit approval.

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
[checks]: router-os.md#failure-and-cleanup
[changes]: router-os.md#proposed-pull-requests
[observation]: router-os.md#tagged-vlan-99-entering-port-4
[network]: ../../network/WI-0004-rebuild-the-home-network/README.md
[recovery]:
  ../../network/WI-0004-rebuild-the-home-network/recovery.md#prove-the-rebuild
