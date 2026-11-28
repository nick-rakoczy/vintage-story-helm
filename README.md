# Vintage Story Helm chart

This chart runs the [DarkMatterProductions Vintage Story image](https://github.com/DarkMatterProductions/vintagestory) as a single Kubernetes Deployment. It follows the image maintainer's guidance: persistent data at `/vintagestory/data`, TCP and UDP on port `42420`, a pinned game version, and no public raw RCON endpoint.

## Install

```bash
helm install vintage-story . \
  --namespace vintage-story \
  --create-namespace \
  --set server.name="My Vintage Story Server"
```

The default `LoadBalancer` Service exposes TCP and UDP port `42420`. Check its address with:

```bash
kubectl get service -n vintage-story vintage-story
```

Clusters without a load balancer can set `service.type=NodePort`. A plain HTTP Ingress cannot carry the game's TCP and UDP traffic.

## Credentials

For production, create a Secret instead of putting passwords in a values file:

```bash
kubectl create secret generic vintage-story-credentials \
  --namespace vintage-story \
  --from-literal=server-password='change-this' \
  --from-literal=rcon-password='change-this-too' \
  --from-literal=rcon-web-secret-key='use-a-long-random-value' \
  --from-literal=rcon-web-password='another-password'

helm upgrade --install vintage-story . \
  --namespace vintage-story \
  --create-namespace \
  --set secrets.existingSecret=vintage-story-credentials
```

The game password is optional. The three RCON values are required only when `rcon.enabled=true`.

## Configuration behavior

The container creates `serverconfig.json` on the first start and preserves it after that. Changing `server.*` values does not rewrite an existing config. To apply those changes, temporarily set `forceRegenerateConfig=true` for one upgrade, wait for a successful start, and set it back to `false`. Regeneration creates `serverconfig.json.backup` on the data volume.

The chart accepts current image options that do not yet have structured values through `extraEnv`. Use `extraEnvVars` when an environment variable comes from a Secret or ConfigMap.

World settings have a separate map because the image's environment variable
mapping does not support arbitrary world options:

```yaml
worldConfiguration:
  deathPunishment: keep
  graceTimer: 2
  saplingGrowthRate: 2
```

The chart merges this map into `WorldConfig.WorldConfiguration` in
`serverconfig.json` on each container start. It converts values to strings and
preserves other config fields. A values change restarts the pod. Removing a key
leaves its previous JSON value in place; `forceRegenerateConfig=true` rebuilds
the config from the image defaults and current values, then applies this map.

These JSON settings only initialize **new worlds**. For an existing world, run
`/worldconfig deathPunishment keep` and `/worldconfig saplingGrowthRate 2` through
the game console or RCON, then restart the server. `graceTimer` only applies at
world creation. Regenerating `serverconfig.json` does not change the settings
stored in a saved world. See the [world configuration reference](https://wiki.vintagestory.at/World_Configuration/en).

The default resource request follows the official estimate of 1 GiB base memory plus roughly 300 MiB per player for the default 16-player server. Increase memory when adding mods or raising `server.maxClients`.

## Mods

`mods` accepts direct HTTP/HTTPS download URLs from any host, alongside existing
Vintage Story short download paths:

```yaml
mods:
  - 72291/vsvanillaplus_0.1.5.zip
  - https://example.com/releases/custom-mod.zip
```

URLs must end with the mod filename (such as `.zip` or `.dll`); query strings
are supported and excluded from the saved filename. Redirects are followed.
Mods download before server startup; failed downloads prevent startup and are
retried on the next container start. Existing filenames are skipped, so use
distinct, versioned filenames. Removing an entry leaves its file on the PVC.

## Mod configuration

Set `modConfigs` in your values file to edit JSON files in the data volume's
`ModConfig` directory. Use the exact filename and settings expected by the mod.
For example (replace this example filename and options with your mod's):

```yaml
modConfigs:
  examplemod.json:
    enabled: true
    multiplier: 2
```

Apply your file with `helm upgrade --install vintage-story . --namespace
vintage-story -f my-values.yaml` (on one line). Changes restart the pod; an init
container writes the files before the server starts. With `modConfigMerge: true`
(the default), objects are merged recursively, preserving unspecified keys.
Explicit values override existing values; arrays are replaced as a whole, and
`null` writes a JSON null rather than deleting a key. Set `modConfigMerge: false`
to replace entire files instead. Invalid existing JSON stops startup in merge
mode without overwriting the file.

To keep a mod's generated initial configuration, start it once without an entry
in `modConfigs`, then add only your desired overrides. The chart runs before mods
start, so an entry for a missing file creates it from the supplied values and
does not wait for mod defaults to be generated. Inspect a generated file with:

```bash
kubectl exec -n vintage-story deployment/vintage-story -- \
  cat /vintagestory/data/ModConfig/examplemod.json
```

In merge mode, only the settings you want to override need to go in your values file.
The previous contents of a changed file are kept as `<filename>.backup` (the
latest backup only). Other files are preserved. Removing an entry stops managing
it and leaves the file on the volume. Managed files are reapplied on pod creation;
changes a mod makes to explicitly configured keys are overwritten at the next pod creation.
Nested paths such as `example/options.json` are supported. This feature supports
JSON objects and arrays; keep credentials out of it because values are stored in
a ConfigMap. `forceRegenerateConfig` is not needed for mod configuration changes.

## RCON web UI

Raw RCON is unencrypted. The chart pins it to `127.0.0.1` inside the pod and does not create a Service for port `42425`. Set `rcon.enabled=true` to enable the bundled web UI. Supply its required secrets, then use its ClusterIP Service or configure `rcon.web.ingress` with TLS.

OAuth stays disabled in the structured defaults. The image maintainer recommends OAuth only behind HTTPS. Its provider settings can be supplied through `extraEnvVars` from a Secret.

## Upgrades and removal

Back up the PVC before changing `image.tag` or `mods`. The image maintainer specifically warns that game and mod upgrades can make worlds incompatible.

The chart-created PVC has `helm.sh/resource-policy: keep` by default, so `helm uninstall` leaves world data behind. Delete it manually only when the data is no longer needed.
