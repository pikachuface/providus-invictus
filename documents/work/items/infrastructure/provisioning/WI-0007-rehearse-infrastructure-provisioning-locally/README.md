---
status: in-progress
---

# Rehearse infrastructure provisioning locally (WI-0007)

Catch provisioning mistakes on the workstation before using the
same configuration and provisioning steps on real hardware.

**Design only.** The owner agreed to plan the lab now and grow
it alongside provisioning. That lets us check the first network
changes before the rest of the infrastructure is ready.

<details open>
<summary><strong>Contents</strong></summary>

- [Proposed first rehearsal](#proposed-first-rehearsal)
- [Acceptance checks](#acceptance-checks)
- [Decisions for the owner](#decisions-for-the-owner)
- [Later rehearsals](#later-rehearsals)

</details>

## Proposed first rehearsal

Start one disposable, isolated KVM network on the workstation.
Provision MikroTik Cloud Hosted Router (CHR) with the shared
RouterOS configuration and synthetic inputs. Put the operator
on port 3 and use clients to stand in for the access point on
port 2 and the server on port 4.

[WI-0004][network] owns the network policy and recovery procedure.
This first rehearsal would cover switching and gateway access.
Firewall rules, NAT, DHCP, DNS and full recovery come later.
[WI-0002][runner] covers the local test runner. Starting a lab
would require an explicit choice.

## Acceptance checks

These proposed checks have **not run**. A pass would describe
the virtual links only. Physical cabling and Wi-Fi need their
own checks.

- [ ] Stop before provisioning unless the target belongs to this
      run and the lab has no path to the home network or internet.
- [ ] Open a fresh router login from untagged port 3 on Trusted
      VLAN 90. Confirm the port rejects frames tagged for VLAN 40.
- [ ] Observe tagged VLAN 30 traffic between ports 2 and 4.
      On port 4, reach the Management gateway without a tag
      (VLAN 99) and the Servers gateway with a VLAN 40 tag.
- [ ] Check Personal traffic on port 2 against the revision under
      test. At `10737b6` the [bridge] admits it untagged.
      For the [tagged-only target][ports] in [PR #44][ap]
      (`338781b`), require a VLAN 10 tag for Personal and reject
      untagged frames.
- [ ] Repeat provisioning with unchanged inputs. Confirm the
      second plan proposes no changes and repeat the login and
      traffic checks.
- [ ] After success or a forced failure, remove only this run’s
      resources. Confirm a fresh run can start.

## Decisions for the owner

Next, put the proposal through independent architecture review.
Before approving implementation, the owner needs to decide
which steps must stay shared with deployment and what evidence
of isolation and safe cleanup to require.

Live changes and production tests require separate approval.

## Later rehearsals

The following ideas remain untested and outside the first run.

- Provision Proxmox on KVM and create one nested VM. Run Talos
  Linux directly on KVM for Kubernetes checks. Can we provision
  the same worker on either KVM or Proxmox by changing only its
  placement, resources and network connections? Check that it
  joins the same control plane and runs the same workload.
- Consider local restores from private backups only after a
  separate review of isolation and data removal. Keep private
  data out of GitHub Actions. CI could run a few general checks
  with synthetic inputs.

[network]: ../../network/WI-0004-rebuild-the-home-network/README.md
[runner]:
  ../../../development/test-runner/WI-0002-run-infrastructure-tests/README.md#scope
[bridge]:
  ../../../../../../infrastructure/network/sites/home/open-tofu/router-os/switching/bridge.tf
[ap]: https://github.com/pikachuface/magnum-opus/pull/44
[ports]:
  ../../network/WI-0004-rebuild-the-home-network/access.md#connect-the-ports
