# Open the path from port 3 to the RouterOS REST API over HTTPS
# for the first OpenTofu run. Use a fresh router without a default
# configuration.

# Tested only on a disposable CHR guest, never on an RB5009.
# Rebuilding port 3 can disconnect a session over that port.

# Run every line on the console as admin, in this order. A line that
# prints or asks anything has failed. Replace the placeholders first.

# Use only letters and digits in both passwords.
#   <port 3 factory name>  factory name of the workstation port
#   <bridge MAC>           fixed MAC address of the bridge
#   <admin password>       new password for admin
#   <opentofu password>    password for the opentofu account

# A fresh router accepts admin without a password, even over
# the binary API.
/user/set admin password=<admin password>

# Turn off unencrypted logins, the binary API and the unused
# reverse proxy.
/ip/service/disable telnet,ftp,www,api,api-ssl,reverse-proxy

# RouterOS signs its own certificate only if it may sign others.
# The private key stays on the router. One day covers a rehearsal.
/certificate/add name=api common-name=10.10.99.1 subject-alt-name=IP:10.10.99.1 days-valid=1 key-usage=key-cert-sign,digital-signature,key-encipherment,tls-server
/certificate/sign api as-value
/certificate/export-certificate api file-name=api
# www-ssl serves REST and also WebFig.
# RouterOS can refuse a certificate for a moment after signing it.
:retry command={/ip/service/set www-ssl certificate=api tls-version=only-1.2 disabled=no} delay=1 max=5

# REST needs both API rights, even with the binary API off.
/user/group/add name=opentofu policy=read,write,api,rest-api
/user/add name=opentofu group=opentofu password=<opentofu password>

# OpenTofu creates its own disabled client on the WAN port.
/ip/dhcp-client/remove [find]
/interface/ethernet/set [find default-name=<port 3 factory name>] name=port_3_personal_workstation
/interface/bridge/add name=switch-bridge auto-mac=no admin-mac=<bridge MAC> vlan-filtering=yes
/interface/bridge/port/add bridge=switch-bridge interface=port_3_personal_workstation pvid=90 frame-types=admit-only-untagged-and-priority-tagged ingress-filtering=yes

# Match the IDs and gateways in vlans/trusted.yaml and
# vlans/management.yaml.

# RouterOS adds VLANs 90 and 99 to the bridge by itself.
# Leave the VLAN table to OpenTofu.
/interface/vlan/add name=vlan-trusted vlan-id=90 interface=switch-bridge
/interface/vlan/add name=vlan-management vlan-id=99 interface=switch-bridge
/ip/address/add address=10.10.90.1/24 interface=vlan-trusted
/ip/address/add address=10.10.99.1/24 interface=vlan-management

# A new bridge port needs about three seconds before it forwards.
# With nothing connected to port 3, this line waits forever.
:while ([/interface/bridge/port/get [find interface=port_3_personal_workstation] forwarding]!=true) do={:delay 100ms}

# Then give the workstation on port 3 its address from
# vlans/trusted.yaml and a route to 10.10.99.0/24 through
# 10.10.90.1. Save the certificate for router_ca_file:
#   :put [/file/get api.crt contents]
