param(
    [ValidateSet("Initialize", "Continue")]
    [string]$Mode = "Initialize"
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$composeFile = Join-Path $repoRoot "docker-compose.integration.yml"
$composeEnvFile = Join-Path $repoRoot "docker\integration.compose.env"
$projectName = "gridd-itest-20261205-1539"
$approvalRecordPath = Join-Path $repoRoot "docker\integration.climate-approval.json"
$expectedServices = @(
    "postgres",
    "redis",
    "kafka",
    "api",
    "gateway",
    "kafka-consumer",
    "climate-prediction",
    "external-data-acquisition",
    "web"
)
$expectedVolumes = @(
    "gridd-itest-20261205-1539-postgres-data",
    "gridd-itest-20261205-1539-redis-data",
    "gridd-itest-20261205-1539-kafka-data",
    "gridd-itest-20261205-1539-ai-state"
)
$expectedNetworks = @(
    "gridd-itest-20261205-1539",
    "gridd-itest-20261205-1539-gateway-egress"
)
$expectedImages = @(
    "gridd-api:integration-20261205-1539",
    "gridd-climate-prediction:integration-20261205-1539",
    "gridd-web:integration-20261205-1539"
)
$imageByService = @{
    api = "gridd-api:integration-20261205-1539"
    "kafka-consumer" = "gridd-api:integration-20261205-1539"
    "external-data-acquisition" = "gridd-api:integration-20261205-1539"
    "climate-prediction" = "gridd-climate-prediction:integration-20261205-1539"
    web = "gridd-web:integration-20261205-1539"
}
$backendServices = @("api", "kafka-consumer", "climate-prediction", "external-data-acquisition")
$climateManifestPath = Join-Path $repoRoot "dt_services\climate_prediction\artifacts\manifest.json"

foreach ($path in @($composeFile, $composeEnvFile, $approvalRecordPath)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Required integration configuration file is missing."
    }
}
if (-not (Test-Path -LiteralPath $climateManifestPath -PathType Leaf)) {
    throw "The Climate Prediction artifact manifest is missing."
}
$climateManifest = Get-Content -LiteralPath $climateManifestPath -Raw | ConvertFrom-Json
$approvalRecord = Get-Content -LiteralPath $approvalRecordPath -Raw | ConvertFrom-Json
$expectedScalerDigests = @()
foreach ($zone in $climateManifest.zones.PSObject.Properties) {
    foreach ($artifactName in @("scaler_x", "scaler_y")) {
        $digest = [string]$zone.Value.files.PSObject.Properties[$artifactName].Value.sha256
        if ($digest -notmatch '^[0-9a-f]{64}$') {
            throw "The Climate Prediction manifest contains an invalid scaler digest."
        }
        $expectedScalerDigests += $digest
    }
}
if ($expectedScalerDigests.Count -ne 12 -or @($expectedScalerDigests | Sort-Object -Unique).Count -ne 12) {
    throw "The Climate Prediction manifest must define twelve unique scaler digests."
}
if ($approvalRecord.record_type -ne "human-reported-approval" -or
    $approvalRecord.approver -ne "Karina" -or
    $approvalRecord.approver_role -ne "Climate Prediction model owner" -or
    $approvalRecord.reported_by -ne "project requester" -or
    $approvalRecord.reported_on -ne "2026-12-05" -or
    $approvalRecord.scope_project -ne $projectName -or
    $approvalRecord.cryptographic_attestation -ne $false -or
    $approvalRecord.manifest_provenance_status -ne "not_cryptographically_verified" -or
    $approvalRecord.manifest_source_commit_claim -ne $climateManifest.source.commit -or
    $climateManifest.trust.provenance_status -ne "not_cryptographically_verified" -or
    $climateManifest.trust.joblib_deserialization_approved -ne $false) {
    throw "The integration human-approval record is invalid or claims cryptographic approval."
}
$recordScalerDigests = @($approvalRecord.approved_scaler_sha256)
if ($recordScalerDigests.Count -ne 12 -or
    (@($recordScalerDigests | Sort-Object -Unique) -join "|") -ne
    (@($expectedScalerDigests | Sort-Object -Unique) -join "|")) {
    throw "The human-approval record must cover exactly the twelve manifest scaler digests."
}

$composeSource = Get-Content -LiteralPath $composeFile -Raw
if ($composeSource -match '\$\{|\benv_file\s*:') {
    throw "Compose must not interpolate variables or load service env files."
}
if ($composeSource -match '(?i)kafka\.gridd-dt\.ca|backend[\\/](secret|secrets)|\.(crt|pem|key)\b') {
    throw "Compose contains a broker endpoint or certificate reference that is not allowed."
}
if ((Get-Content -LiteralPath $composeEnvFile -Raw) -match '^\s*[^#\s].*=') {
    throw "The explicit Compose interpolation file must not contain variables."
}

$oldEnvironment = @{}
foreach ($name in @("COMPOSE_FILE", "COMPOSE_ENV_FILES", "COMPOSE_PROJECT_NAME", "COMPOSE_PROFILES")) {
    $oldEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
    Remove-Item -Path ("Env:" + $name) -ErrorAction SilentlyContinue
}

try {
    $configOutput = & docker compose `
        --project-name $projectName `
        --env-file $composeEnvFile `
        --file $composeFile `
        --profile application `
        --profile open-meteo `
        config --format json 2>$null
    if ($LASTEXITCODE -ne 0) {
        throw "docker compose config failed; no services were started."
    }
    $config = ($configOutput -join [Environment]::NewLine) | ConvertFrom-Json
}
finally {
    foreach ($name in $oldEnvironment.Keys) {
        if ($null -eq $oldEnvironment[$name]) {
            Remove-Item -Path ("Env:" + $name) -ErrorAction SilentlyContinue
        } else {
            [Environment]::SetEnvironmentVariable($name, $oldEnvironment[$name], "Process")
        }
    }
}

$serviceNames = @($config.services.PSObject.Properties.Name | Sort-Object)
$expectedServiceNames = @($expectedServices | Sort-Object)
if (($serviceNames -join "|") -ne ($expectedServiceNames -join "|")) {
    throw "Resolved Compose does not contain exactly the expected nine services."
}
if ($config.name -ne $projectName) {
    throw "Resolved Compose project name does not match the isolated test project."
}
$resolvedClimateEnvironment = $config.services.'climate-prediction'.environment
$resolvedClimateService = $config.services.'climate-prediction'
if ($resolvedClimateEnvironment.AI_ISOLATED_ENVIRONMENT -ne "true" -or
    $resolvedClimateEnvironment.AI_ARTIFACT_MANIFEST_PATH -ne "/app/dt_services/climate_prediction/artifacts/manifest.json" -or
    $resolvedClimateEnvironment.AI_STATE_DIR -ne "/var/lib/ai-predictions" -or
    $resolvedClimateEnvironment.AI_PREDICTION_LEDGER_PATH -ne "/var/lib/ai-predictions/predictions.sqlite3" -or
    $resolvedClimateEnvironment.AI_PREDICTION_HEARTBEAT_PATH -ne "/var/lib/ai-predictions/heartbeat" -or
    $resolvedClimateEnvironment.HOME -ne "/tmp" -or
    $resolvedClimateEnvironment.KERAS_HOME -ne "/tmp/.keras" -or
    $resolvedClimateEnvironment.XDG_CACHE_HOME -ne "/tmp/.cache") {
    throw "Climate Prediction artifact isolation or state paths are unexpected."
}
if (-not $resolvedClimateService.read_only -or
    @($resolvedClimateService.cap_drop) -notcontains "ALL" -or
    @($resolvedClimateService.security_opt) -notcontains "no-new-privileges:true" -or
    @($resolvedClimateService.tmpfs | Where-Object { $_ -eq "/tmp:rw,noexec,nosuid,size=64m" }).Count -ne 1) {
    throw "Climate Prediction must use a read-only root, no added capabilities, no-new-privileges, and a restricted temporary filesystem."
}
$resolvedApprovalRaw = [string]$resolvedClimateEnvironment.AI_APPROVED_SCALER_SHA256
$resolvedApprovalConfigured = -not [string]::IsNullOrWhiteSpace($resolvedApprovalRaw)
$resolvedApprovalMatchesManifest = $false
if ($resolvedApprovalConfigured) {
    $resolvedApprovalTokens = @(
        $resolvedApprovalRaw -split '[\s,;]+' |
            Where-Object { $_ } |
            ForEach-Object { $_.Trim().Trim("'").Trim('"').ToLowerInvariant() }
    )
    if (@($resolvedApprovalTokens | Where-Object { $_ -notmatch '^[0-9a-f]{64}$' }).Count -gt 0 -or
        $resolvedApprovalTokens.Count -ne 12 -or
        (@($resolvedApprovalTokens | Sort-Object -Unique) -join "|") -ne (@($expectedScalerDigests | Sort-Object -Unique) -join "|")) {
        throw "The configured Climate Prediction scaler approvals do not match all twelve manifest digests."
    }
    $resolvedApprovalMatchesManifest = $true
}

$resolvedText = $config | ConvertTo-Json -Depth 100 -Compress
if ($resolvedText -match '(?i)kafka\.gridd-dt\.ca|localhost:19092|127\.0\.0\.1:19092') {
    throw "Resolved Compose contains a reference to the GRIDD or shared Kafka endpoint."
}
if ($resolvedText -match '(?i)backend[\\/](secret|secrets)|\.(crt|pem|key)\b') {
    throw "Resolved Compose contains a certificate or secret mount."
}

foreach ($serviceName in $serviceNames) {
    $service = $config.services.PSObject.Properties[$serviceName].Value
    $serviceNetworks = @($service.networks.PSObject.Properties.Name | Sort-Object)
    if ($serviceName -eq "gateway") {
        if (($serviceNetworks -join "|") -ne "gateway-egress|integration") {
            throw "The gateway must use only the integration and dedicated gateway networks."
        }
    } elseif (($serviceNetworks -join "|") -ne "integration") {
        throw "Only the gateway may use a network other than the isolated integration network."
    }
    if ($service.PSObject.Properties.Name -contains "env_file") {
        throw "A service still loads an env_file."
    }
    $mountText = @($service.volumes | ConvertTo-Json -Depth 20 -Compress) -join ""
    if ($mountText -match '(?i)backend[\\/](secret|secrets)|\.(crt|pem|key)\b') {
        throw "A service still mounts a certificate or secret."
    }
    $commandText = @($service.command) -join " "
    if ($commandText -match '(?i)migrate|seed_gridd') {
        throw "A service command would run migrations or seed data automatically."
    }
}

foreach ($serviceName in $backendServices) {
    $service = $config.services.PSObject.Properties[$serviceName].Value
    $environment = $service.environment
    foreach ($required in @{
        DB_ENGINE = "postgres"
        DB_NAME = "gridd_integration"
        DB_HOST = "postgres"
        REDIS_URL = "redis://redis:6379/0"
        EVENT_BUS = "kafka"
        KAFKA_BOOTSTRAP_SERVERS = "kafka:9092"
        KAFKA_SECURITY_PROTOCOL = "PLAINTEXT"
        KAFKA_USERNAME = ""
        KAFKA_PASSWORD = ""
        KAFKA_CA_CERT_PATH = ""
        KAFKA_SENSORS_BOOTSTRAP_SERVERS = "kafka:9092"
        KAFKA_SENSORS_SECURITY_PROTOCOL = "PLAINTEXT"
        KAFKA_SENSORS_USERNAME = ""
        KAFKA_SENSORS_PASSWORD = ""
        KAFKA_SENSORS_CA_CERT_PATH = ""
        KAFKA_CONSUMER_GROUP_PREFIX = $projectName
        RUN_MIGRATIONS = "false"
    }.GetEnumerator()) {
        $actual = $environment.PSObject.Properties[$required.Key]
        if ($null -eq $actual -or [string]$actual.Value -ne $required.Value) {
            throw "A backend service has an unexpected isolation setting."
        }
    }
    foreach ($key in @(
        "KAFKA_TOPIC_TEMPERATURE",
        "KAFKA_TOPIC_HUMIDITY",
        "KAFKA_TOPIC_CO2",
        "KAFKA_TOPIC_SOUND",
        "KAFKA_TOPIC_OCCUPANCY",
        "KAFKA_TOPIC_INGESTION_OBSERVATIONS",
        "KAFKA_TOPIC_ALARMS_EVENTS",
        "KAFKA_TOPIC_ALARMS_COMMANDS",
        "KAFKA_TOPIC_DATABASE_EVENTS",
        "KAFKA_TOPIC_DATABASE_REPLIES",
        "KAFKA_TOPIC_AI_PREDICTIONS",
        "KAFKA_TOPIC_HVAC_ENERGY_ESTIMATES"
    )) {
        $topic = $environment.PSObject.Properties[$key]
        if ($null -eq $topic -or -not ([string]$topic.Value).StartsWith("gridd.itest.20261205.")) {
            throw "A backend service has a topic outside the integration namespace."
        }
    }
    if ($service.profiles -notcontains "application" -and $serviceName -ne "external-data-acquisition") {
        throw "Application services must require explicit profile activation."
    }
}

$expectedBuildTargets = @{
    api = "api"
    "kafka-consumer" = "api"
    "external-data-acquisition" = "api"
    "climate-prediction" = "climate-prediction"
}
foreach ($serviceName in $imageByService.Keys) {
    $service = $config.services.PSObject.Properties[$serviceName].Value
    if ($service.image -ne $imageByService[$serviceName]) {
        throw "An application service does not use its isolated test image tag."
    }
    if ($serviceName -ne "web" -and $service.build.target -ne $expectedBuildTargets[$serviceName]) {
        throw "An application service does not use the expected Dockerfile target."
    }
    if ($serviceName -eq "web" -and $service.build.context -ne (Join-Path $repoRoot "ui")) {
        throw "The frontend image does not build from the existing UI Dockerfile context."
    }
}

foreach ($image in $expectedImages) {
    if ($image -match ':latest$') {
        throw "An application image would replace a latest tag."
    }
}

foreach ($serviceName in @("postgres", "redis", "kafka")) {
    $service = $config.services.PSObject.Properties[$serviceName].Value
    if ($null -ne $service.ports -and @($service.ports).Count -gt 0) {
        throw "An infrastructure service must not publish a host port."
    }
}
foreach ($serviceName in @("api", "web")) {
    $service = $config.services.PSObject.Properties[$serviceName].Value
    if ($null -ne $service.ports -and @($service.ports).Count -gt 0) {
        throw "Only the gateway may publish a host port."
    }
}
$gatewayService = $config.services.gateway
if ($gatewayService.image -ne "nginx:1.28-alpine" -or
    $gatewayService.pull_policy -ne "never" -or
    $gatewayService.profiles -notcontains "application" -or
    $null -ne $gatewayService.build -or
    @($gatewayService.ports).Count -ne 1 -or
    $gatewayService.ports[0].host_ip -ne "127.0.0.1" -or
    $gatewayService.ports[0].published -ne "18081" -or
    $gatewayService.ports[0].target -ne 8080 -or
    $gatewayService.ports[0].protocol -ne "tcp") {
    throw "The gateway image, profile, or localhost-only port mapping is unexpected."
}
if (@($gatewayService.volumes).Count -ne 1 -or
    $gatewayService.volumes[0].target -ne "/etc/nginx/conf.d/default.conf" -or
    $gatewayService.volumes[0].read_only -ne $true -or
    -not (Test-Path -LiteralPath $gatewayService.volumes[0].source -PathType Leaf)) {
    throw "The gateway must use the existing read-only integration proxy configuration."
}
$gatewayConfigText = Get-Content -LiteralPath $gatewayService.volumes[0].source -Raw
if ($gatewayConfigText -notmatch '(?s)location\s+/api/\s*\{[^}]*proxy_pass\s+http://gridd_api;' -or
    $gatewayConfigText -notmatch '(?s)location\s+/ws/\s*\{[^}]*proxy_pass\s+http://gridd_api;[^}]*proxy_set_header\s+Upgrade\s+\$http_upgrade;' -or
    $gatewayConfigText -notmatch '(?s)location\s+/\s*\{[^}]*proxy_pass\s+http://gridd_web;') {
    throw "The gateway must route /api and /ws to Django and the application paths to React."
}

foreach ($volumeName in $expectedVolumes) {
    $volume = $config.volumes.PSObject.Properties | Where-Object { $_.Value.name -eq $volumeName }
    if (-not $volume -or $volume.Value.external -eq $true) {
        throw "A test volume is missing or configured as external."
    }
}
if ($config.networks.integration.name -ne $projectName -or $config.networks.integration.internal -ne $true) {
    throw "The isolated internal test network is missing."
}
$gatewayNetworkConfig = $config.networks.PSObject.Properties["gateway-egress"].Value
if ($null -eq $gatewayNetworkConfig -or
    $gatewayNetworkConfig.name -ne "$projectName-gateway-egress" -or
    $gatewayNetworkConfig.driver -ne "bridge" -or
    $gatewayNetworkConfig.internal -eq $true) {
    throw "The dedicated non-internal gateway network is missing or misconfigured."
}

$existingVolumes = @(& docker volume ls --format "{{.Name}}")
if ($LASTEXITCODE -ne 0) {
    throw "Could not verify existing Docker volumes."
}
$existingNetworks = @(& docker network ls --format "{{.Name}}")
if ($LASTEXITCODE -ne 0) {
    throw "Could not verify existing Docker networks."
}
$existingImages = @(& docker image ls --format "{{.Repository}}:{{.Tag}}")
if ($LASTEXITCODE -ne 0) {
    throw "Could not verify existing Docker image tags."
}
$existingProjectsOutput = & docker compose ls --all --format json
if ($LASTEXITCODE -ne 0) {
    throw "Could not verify existing Docker Compose project names."
}
$existingProjects = @($existingProjectsOutput | ConvertFrom-Json)

if ($Mode -eq "Initialize") {
    foreach ($volumeName in $expectedVolumes) {
        if ($existingVolumes -contains $volumeName) {
            throw "A proposed test volume already exists; choose a fresh project identifier."
        }
    }
    foreach ($networkName in $expectedNetworks) {
        if ($existingNetworks -contains $networkName) {
            throw "A proposed test network already exists; choose a fresh project identifier."
        }
    }
    foreach ($image in $expectedImages) {
        if ($existingImages -contains $image) {
            throw "A proposed test image tag already exists; choose a fresh project identifier."
        }
    }
    if (@($existingProjects | Where-Object { $_.Name -eq $projectName }).Count -gt 0) {
        throw "The proposed test project name already exists; choose a fresh project identifier."
    }
    $existingProjectContainers = @(& docker ps -aq --filter "label=com.docker.compose.project=$projectName")
    if ($LASTEXITCODE -ne 0) {
        throw "Could not verify existing project containers."
    }
    if ($existingProjectContainers.Count -gt 0) {
        throw "The proposed test project already has containers."
    }
    Write-Output "PASS: initialization mode confirms the project and all test resources are new."
} else {
    if (@($existingProjects | Where-Object { $_.Name -eq $projectName }).Count -eq 0) {
        throw "Continuation mode requires the existing integration Compose project."
    }
    if (-not ($existingNetworks -contains $projectName)) {
        throw "Continuation mode requires the existing integration network."
    }

    $infraVolumeByService = @{
        postgres = "gridd-itest-20261205-1539-postgres-data"
        redis = "gridd-itest-20261205-1539-redis-data"
        kafka = "gridd-itest-20261205-1539-kafka-data"
    }
    foreach ($volumeName in $infraVolumeByService.Values) {
        if (-not ($existingVolumes -contains $volumeName)) {
            throw "A required integration infrastructure volume is missing."
        }
    }
    $containerIds = @(& docker ps -aq --filter "label=com.docker.compose.project=$projectName")
    if ($LASTEXITCODE -ne 0) {
        throw "Could not inspect integration project containers."
    }
    if ($containerIds.Count -lt 3 -or $containerIds.Count -gt 8) {
        throw "Continuation mode allows infrastructure plus only the explicitly validated API, gateway, consumer, Climate Prediction, and web containers."
    }

    $containersByService = @{}
    foreach ($containerId in $containerIds) {
        $containerOutput = & docker inspect $containerId 2>$null
        if ($LASTEXITCODE -ne 0) {
            throw "Could not inspect an integration project container."
        }
        $container = ($containerOutput -join [Environment]::NewLine) | ConvertFrom-Json | Select-Object -First 1
        $serviceName = $container.Config.Labels.'com.docker.compose.service'
        if ($serviceName -notin @("postgres", "redis", "kafka", "api", "gateway", "kafka-consumer", "climate-prediction", "web")) {
            throw "An unexpected application container exists in the integration project."
        }
        $expectedContainerName = "$projectName-$serviceName-1"
        if ($container.Name.TrimStart("/") -ne $expectedContainerName -or
            $container.Config.Labels.'com.docker.compose.project' -ne $projectName) {
            throw "An integration container has an unexpected name or Compose ownership label."
        }
        if ($container.State.Status -ne "running" -or $container.State.Health.Status -ne "healthy") {
            throw "Every running integration container must be healthy."
        }
        if ($serviceName -eq "gateway") {
            if ($container.Config.Image -ne "nginx:1.28-alpine") {
                throw "The gateway container does not use the isolated local gateway image."
            }
            $gatewayHostBindings = @()
            foreach ($binding in $container.HostConfig.PortBindings.PSObject.Properties) {
                if ($null -ne $binding.Value) {
                    $gatewayHostBindings += @($binding.Value)
                }
            }
            $gatewayRuntimeBindings = @()
            foreach ($binding in $container.NetworkSettings.Ports.PSObject.Properties) {
                if ($null -ne $binding.Value) {
                    $gatewayRuntimeBindings += @($binding.Value)
                }
            }
            foreach ($bindingSet in @($gatewayHostBindings, $gatewayRuntimeBindings)) {
                if ($bindingSet.Count -ne 1 -or
                    $bindingSet[0].HostIp -ne "127.0.0.1" -or
                    $bindingSet[0].HostPort -ne "18081") {
                    throw "The gateway must be the only container published on 127.0.0.1:18081."
                }
            }
            $gatewayNetworks = @($container.NetworkSettings.Networks.PSObject.Properties.Name | Sort-Object)
            if (($gatewayNetworks -join "|") -ne "$projectName|$projectName-gateway-egress") {
                throw "The gateway must be attached to exactly the two intended networks."
            }
        } else {
            $hostBindings = @()
            foreach ($binding in $container.HostConfig.PortBindings.PSObject.Properties) {
                if ($null -ne $binding.Value) {
                    $hostBindings += @($binding.Value)
                }
            }
            $runtimeBindings = @()
            foreach ($binding in $container.NetworkSettings.Ports.PSObject.Properties) {
                if ($null -ne $binding.Value) {
                    $runtimeBindings += @($binding.Value)
                }
            }
            if ($hostBindings.Count -gt 0 -or $runtimeBindings.Count -gt 0) {
                throw "Only the gateway may publish a host port."
            }
            $containerNetworks = @($container.NetworkSettings.Networks.PSObject.Properties.Name)
            if ($containerNetworks.Count -ne 1 -or $containerNetworks[0] -ne $projectName) {
                throw "Every non-gateway container must remain on the internal integration network only."
            }
            if ($serviceName -eq "api" -and $container.Config.Image -ne "gridd-api:integration-20261205-1539") {
                throw "The API container does not use the integration API image."
            }
            if ($serviceName -eq "kafka-consumer") {
                if ($container.Config.Image -ne "gridd-api:integration-20261205-1539" -or
                    (@($container.Config.Cmd) -join " ") -ne "python manage.py run_consumers") {
                    throw "The Kafka consumer must use the integration API image and run only run_consumers."
                }
            }
            if ($serviceName -eq "climate-prediction") {
                if ($container.Config.Image -ne "gridd-climate-prediction:integration-20261205-1539" -or
                    (@($container.Config.Cmd) -join " ") -ne "python manage.py run_ai_predictions") {
                    throw "Climate Prediction must use its integration image and the existing scheduler command."
                }
                if (-not $resolvedApprovalMatchesManifest -or
                    $approvalRecord.scope_project -ne $projectName -or
                    $approvalRecord.cryptographic_attestation -ne $false) {
                    throw "Climate Prediction cannot run without the project-scoped human approval record and all twelve manifest scaler digests."
                }
                $runtimeTmpfsPaths = @($container.HostConfig.Tmpfs.PSObject.Properties.Name)
                if (-not $container.HostConfig.ReadonlyRootfs -or
                    @($container.HostConfig.CapDrop) -notcontains "ALL" -or
                    @($container.HostConfig.SecurityOpt) -notcontains "no-new-privileges:true" -or
                    $runtimeTmpfsPaths -notcontains "/tmp" -or
                    $container.Config.User -ne "gridd") {
                    throw "Climate Prediction runtime must be non-root with read-only root and restricted privileges."
                }
            }
            if ($serviceName -eq "web" -and $container.Config.Image -ne "gridd-web:integration-20261205-1539") {
                throw "The web container does not use the isolated integration image."
            }
        }
        if ($containersByService.ContainsKey($serviceName)) {
            throw "Duplicate integration infrastructure service container."
        }
        $containersByService[$serviceName] = $container
    }
    foreach ($serviceName in @("postgres", "redis", "kafka")) {
        if (-not $containersByService.ContainsKey($serviceName)) {
            throw "An integration infrastructure service container is missing."
        }
    }
    if ($containersByService.ContainsKey("gateway") -and -not $containersByService.ContainsKey("api")) {
        throw "The gateway cannot run without the internal API container."
    }
    if ($containersByService.ContainsKey("kafka-consumer") -and -not $containersByService.ContainsKey("api")) {
        throw "The Kafka consumer cannot run without the internal API container."
    }
    if ($containersByService.ContainsKey("climate-prediction") -and
        (-not $containersByService.ContainsKey("api") -or -not $containersByService.ContainsKey("kafka-consumer"))) {
        throw "Climate Prediction cannot run without the healthy internal API and Kafka consumer."
    }
    if ($containersByService.ContainsKey("web") -and -not $containersByService.ContainsKey("api")) {
        throw "The React web container cannot run without the healthy internal API."
    }

    $networkOutput = & docker network inspect $projectName 2>$null
    if ($LASTEXITCODE -ne 0) {
        throw "Could not inspect the integration network."
    }
    $network = ($networkOutput -join [Environment]::NewLine) | ConvertFrom-Json | Select-Object -First 1
    if ($network.Name -ne $projectName -or
        $network.Labels.'com.docker.compose.project' -ne $projectName -or
        $network.Internal -ne $true) {
        throw "The existing integration network has unexpected ownership or is not internal."
    }
    $expectedNetworkContainers = @(
        "$projectName-kafka-1",
        "$projectName-postgres-1",
        "$projectName-redis-1"
    )
    if ($containersByService.ContainsKey("api")) {
        $expectedNetworkContainers += "$projectName-api-1"
    }
    if ($containersByService.ContainsKey("gateway")) {
        $expectedNetworkContainers += "$projectName-gateway-1"
    }
    if ($containersByService.ContainsKey("kafka-consumer")) {
        $expectedNetworkContainers += "$projectName-kafka-consumer-1"
    }
    if ($containersByService.ContainsKey("climate-prediction")) {
        $expectedNetworkContainers += "$projectName-climate-prediction-1"
    }
    if ($containersByService.ContainsKey("web")) {
        $expectedNetworkContainers += "$projectName-web-1"
    }
    $expectedNetworkContainers = @($expectedNetworkContainers | Sort-Object)
    $attachedNetworkContainers = @(
        $network.Containers.PSObject.Properties | ForEach-Object { $_.Value.Name } | Sort-Object
    )
    if (($attachedNetworkContainers -join "|") -ne ($expectedNetworkContainers -join "|")) {
        throw "The integration network contains an unexpected container."
    }

    $gatewayNetworkName = "$projectName-gateway-egress"
    if ($containersByService.ContainsKey("gateway")) {
        if (-not ($existingNetworks -contains $gatewayNetworkName)) {
            throw "The gateway's dedicated network is missing."
        }
        $gatewayNetworkOutput = & docker network inspect $gatewayNetworkName 2>$null
        if ($LASTEXITCODE -ne 0) {
            throw "Could not inspect the gateway's dedicated network."
        }
        $gatewayNetwork = ($gatewayNetworkOutput -join [Environment]::NewLine) | ConvertFrom-Json | Select-Object -First 1
        if ($gatewayNetwork.Name -ne $gatewayNetworkName -or
            $gatewayNetwork.Labels.'com.docker.compose.project' -ne $projectName -or
            $gatewayNetwork.Internal -ne $false -or
            $gatewayNetwork.Driver -ne "bridge") {
            throw "The gateway network has unexpected ownership or configuration."
        }
        $gatewayNetworkContainers = @(
            $gatewayNetwork.Containers.PSObject.Properties | ForEach-Object { $_.Value.Name }
        )
        if ($gatewayNetworkContainers.Count -ne 1 -or
            $gatewayNetworkContainers[0] -ne "$projectName-gateway-1") {
            throw "Only the gateway may attach to its non-internal network."
        }
    } elseif ($existingNetworks -contains $gatewayNetworkName) {
        throw "The gateway network exists before the gateway service is running."
    }

    $integrationVolumeNames = @()
    foreach ($serviceName in @("postgres", "redis", "kafka")) {
        $volumeName = $infraVolumeByService[$serviceName]
        $volumeOutput = & docker volume inspect $volumeName 2>$null
        if ($LASTEXITCODE -ne 0) {
            throw "Could not inspect an integration infrastructure volume."
        }
        $volume = ($volumeOutput -join [Environment]::NewLine) | ConvertFrom-Json | Select-Object -First 1
        if ($volume.Name -ne $volumeName -or
            $volume.Labels.'com.docker.compose.project' -ne $projectName -or
            $volume.Labels.'com.docker.compose.volume' -ne "$serviceName-data") {
            throw "An integration volume has unexpected ownership labels."
        }
        $volumeUsers = @(& docker ps -a --filter "volume=$volumeName" --format "{{.Names}}")
        if ($LASTEXITCODE -ne 0 -or
            $volumeUsers.Count -ne 1 -or
            $volumeUsers[0] -ne "$projectName-$serviceName-1") {
            throw "An integration volume is missing, shared, or attached to the wrong service."
        }
        $expectedDestination = switch ($serviceName) {
            "postgres" { "/var/lib/postgresql/data" }
            "redis" { "/data" }
            "kafka" { "/var/lib/kafka/data" }
        }
        $matchingMounts = @(
            $containersByService[$serviceName].Mounts |
                Where-Object { $_.Name -eq $volumeName -and $_.Destination -eq $expectedDestination }
        )
        if ($matchingMounts.Count -ne 1) {
            throw "An integration volume is not mounted at its expected service path."
        }
        $integrationVolumeNames += @(
            $containersByService[$serviceName].Mounts |
                Where-Object { $_.Type -eq "volume" } |
                ForEach-Object { $_.Name }
        )
    }
    $aiStateVolumeName = "gridd-itest-20261205-1539-ai-state"
    if ($containersByService.ContainsKey("climate-prediction")) {
        if (-not ($existingVolumes -contains $aiStateVolumeName)) {
            throw "Climate Prediction requires its dedicated integration state volume."
        }
        $aiVolumeOutput = & docker volume inspect $aiStateVolumeName 2>$null
        if ($LASTEXITCODE -ne 0) {
            throw "Could not inspect the Climate Prediction state volume."
        }
        $aiVolume = ($aiVolumeOutput -join [Environment]::NewLine) | ConvertFrom-Json | Select-Object -First 1
        $aiVolumeUsers = @(& docker ps -a --filter "volume=$aiStateVolumeName" --format "{{.Names}}")
        $aiMounts = @(
            $containersByService["climate-prediction"].Mounts |
                Where-Object { $_.Name -eq $aiStateVolumeName -and $_.Destination -eq "/var/lib/ai-predictions" }
        )
        if ($aiVolume.Name -ne $aiStateVolumeName -or
            $aiVolume.Labels.'com.docker.compose.project' -ne $projectName -or
            $aiVolume.Labels.'com.docker.compose.volume' -ne "ai-prediction-state" -or
            $aiVolumeUsers.Count -ne 1 -or
            $aiVolumeUsers[0] -ne "$projectName-climate-prediction-1" -or
            $aiMounts.Count -ne 1) {
            throw "The Climate Prediction state volume is not exclusively owned by its integration service."
        }
        $integrationVolumeNames += $aiStateVolumeName
    } elseif ($existingVolumes -contains $aiStateVolumeName) {
        throw "The Climate Prediction state volume exists without its validated service."
    }

    $griddLocalIds = @(& docker ps -aq --filter "label=com.docker.compose.project=gridd-local")
    if ($LASTEXITCODE -ne 0) {
        throw "Could not inspect gridd-local container volume ownership."
    }
    $griddLocalVolumes = @()
    foreach ($containerId in $griddLocalIds) {
        $containerOutput = & docker inspect $containerId 2>$null
        if ($LASTEXITCODE -ne 0) {
            throw "Could not inspect a gridd-local container."
        }
        $container = ($containerOutput -join [Environment]::NewLine) | ConvertFrom-Json | Select-Object -First 1
        $griddLocalVolumes += @(
            $container.Mounts |
                Where-Object { $_.Type -eq "volume" } |
                ForEach-Object { $_.Name }
        )
    }
    if (@($integrationVolumeNames | Where-Object { $griddLocalVolumes -contains $_ }).Count -gt 0) {
        throw "An integration volume is shared with gridd-local."
    }

    $resolvedApi = $config.services.api.environment
    if ($resolvedApi.DB_HOST -ne "postgres" -or $resolvedApi.DB_NAME -ne "gridd_integration") {
        throw "The resolved API database is not the isolated integration database."
    }
    if ($resolvedApi.RUN_MIGRATIONS -ne "false") {
        throw "Automatic migrations must remain disabled."
    }
    foreach ($serviceName in $backendServices) {
        $environment = $config.services.PSObject.Properties[$serviceName].Value.environment
        if ($environment.KAFKA_BOOTSTRAP_SERVERS -ne "kafka:9092" -or
            $environment.KAFKA_SENSORS_BOOTSTRAP_SERVERS -ne "kafka:9092") {
            throw "A Kafka connection is not explicitly bound to the local integration broker."
        }
    }
    foreach ($runtimeServiceName in @("api", "kafka-consumer", "climate-prediction")) {
        if (-not $containersByService.ContainsKey($runtimeServiceName)) {
            continue
        }
        $runtimeEnvironment = @{}
        foreach ($entry in $containersByService[$runtimeServiceName].Config.Env) {
            $parts = $entry -split "=", 2
            if ($parts.Count -eq 2) {
                $runtimeEnvironment[$parts[0]] = $parts[1]
            }
        }
        foreach ($required in @{
            DB_HOST = "postgres"
            DB_NAME = "gridd_integration"
            RUN_MIGRATIONS = "false"
            KAFKA_BOOTSTRAP_SERVERS = "kafka:9092"
            KAFKA_SENSORS_BOOTSTRAP_SERVERS = "kafka:9092"
            KAFKA_SECURITY_PROTOCOL = "PLAINTEXT"
            KAFKA_SENSORS_SECURITY_PROTOCOL = "PLAINTEXT"
            KAFKA_CONSUMER_GROUP_PREFIX = $projectName
            KAFKA_CA_CERT_PATH = ""
            KAFKA_SENSORS_CA_CERT_PATH = ""
        }.GetEnumerator()) {
            if ($runtimeEnvironment[$required.Key] -ne $required.Value) {
                throw "A running backend container has an unexpected database, migration, or Kafka setting."
            }
        }
        foreach ($topicKey in @(
            "KAFKA_TOPIC_TEMPERATURE",
            "KAFKA_TOPIC_HUMIDITY",
            "KAFKA_TOPIC_CO2",
            "KAFKA_TOPIC_SOUND",
            "KAFKA_TOPIC_OCCUPANCY",
            "KAFKA_TOPIC_INGESTION_OBSERVATIONS",
            "KAFKA_TOPIC_ALARMS_EVENTS",
            "KAFKA_TOPIC_ALARMS_COMMANDS",
            "KAFKA_TOPIC_DATABASE_EVENTS",
            "KAFKA_TOPIC_DATABASE_REPLIES",
            "KAFKA_TOPIC_AI_PREDICTIONS",
            "KAFKA_TOPIC_HVAC_ENERGY_ESTIMATES"
        )) {
            if (-not $runtimeEnvironment.ContainsKey($topicKey) -or
                -not $runtimeEnvironment[$topicKey].StartsWith("gridd.itest.20261205.")) {
                throw "A running backend container has a topic outside the integration namespace."
            }
        }
        if ($runtimeServiceName -eq "climate-prediction") {
            $runtimeApprovedRaw = [string]$runtimeEnvironment["AI_APPROVED_SCALER_SHA256"]
            $runtimeApprovedTokens = @(
                $runtimeApprovedRaw -split '[\s,;]+' |
                    Where-Object { $_ } |
                    ForEach-Object { $_.Trim().Trim("'").Trim('"').ToLowerInvariant() }
            )
            if ($runtimeEnvironment["AI_ISOLATED_ENVIRONMENT"] -ne "true" -or
                $runtimeEnvironment["AI_ARTIFACT_MANIFEST_PATH"] -ne "/app/dt_services/climate_prediction/artifacts/manifest.json" -or
                -not $resolvedApprovalMatchesManifest -or
                $approvalRecord.scope_project -ne $projectName -or
                $approvalRecord.cryptographic_attestation -ne $false -or
                $runtimeApprovedTokens.Count -ne 12 -or
                (@($runtimeApprovedTokens | Sort-Object -Unique) -join "|") -ne (@($expectedScalerDigests | Sort-Object -Unique) -join "|")) {
                throw "A running Climate Prediction container lacks the isolated environment, scoped human approval, or all twelve manifest scaler digests."
            }
        }
    }
    if ($containersByService.ContainsKey("web")) {
        $webEnvironment = @{}
        foreach ($entry in $containersByService["web"].Config.Env) {
            $parts = $entry -split "=", 2
            if ($parts.Count -eq 2) {
                $webEnvironment[$parts[0]] = $parts[1]
            }
        }
        if ($webEnvironment["HOST"] -ne "0.0.0.0" -or
            $webEnvironment["PORT"] -ne "3000" -or
            $webEnvironment["GRIDD_API_URL"] -ne "http://127.0.0.1:18081" -or
            $webEnvironment["GRIDD_WS_URL"] -ne "ws://127.0.0.1:18081") {
            throw "The web container's browser API/WebSocket URLs or internal listener are unexpected."
        }
    }

    Write-Output "PASS: continuation mode verified resource ownership and healthy allowed containers."
    Write-Output "PASS: the API and infrastructure remain internal; only the gateway may publish a port."
    Write-Output "PASS: gateway network is project-owned and attached only to the gateway."
}

Write-Output "PASS: resolved Compose is isolated and contains exactly nine services."
Write-Output "PASS: Kafka, PostgreSQL, migration, environment, and certificate checks passed."
Write-Output "PASS: no real .env, GRIDD Kafka endpoint, certificate mount, migration, or seed is configured."
if (-not $resolvedApprovalMatchesManifest -or
    $approvalRecord.scope_project -ne $projectName -or
    $approvalRecord.cryptographic_attestation -ne $false) {
    Write-Output "BLOCKED: Climate Prediction must remain stopped until its project-scoped human approval record and scaler digests are valid."
} else {
    Write-Output "PASS: human-reported approval is scoped to the integration project; cryptographic provenance remains unverified."
}
if ($Mode -eq "Initialize") {
    Write-Output "PASS: no containers were started."
}
