mock_provider "helm" {}

variables {
  chart_path          = "../../helm/outsystems"
  crd_bundle_path     = "fixtures/crds"
  crd_bundle_sha256   = "5a18f221f3cc0820d3eb4b148b3777880c1ce86525107264952763c919fae05f"
  crd_manifest_sha256 = "6c3af941c3cfdefd5919b472a615234cd74efd8051ec8b17bbc6391590c8b91b"
  controller_profile  = "../../helm/outsystems/references/values-controllers.yaml"
}

run "disabled_has_no_releases" {
  command = plan
  module {
    source = "../../terraform/modules/platform"
  }
  assert {
    condition     = length(output.release_frontier) == 0
    error_message = "The opt-in platform must remain empty while disabled."
  }
}

run "crds_are_the_first_frontier" {
  command = plan
  module {
    source = "../../terraform/modules/platform"
  }
  variables {
    enabled = true
    phase   = "crds"
  }
  assert {
    condition     = output.release_frontier == ["outsystems-crds-a7be831f3d88df34feeda074"]
    error_message = "The first phase may install only its single CRD owner."
  }
  assert {
    condition     = helm_release.crds["probes.example.invalid"].wait && helm_release.crds["probes.example.invalid"].skip_crds
    error_message = "CRDs must be ordinary readiness-checked templates."
  }
}

run "controllers_follow_crds_and_exclude_runtime" {
  command = plan
  module {
    source = "../../terraform/modules/platform"
  }
  variables {
    enabled = true
  }
  assert {
    condition     = output.release_frontier == ["outsystems-crds-a7be831f3d88df34feeda074", "controllers"]
    error_message = "Controllers must follow the CRD owner without runtime release admission."
  }
  assert {
    condition = (
      helm_release.controllers[0].wait
      && helm_release.controllers[0].wait_for_jobs
      && helm_release.controllers[0].skip_crds
      && !yamldecode(helm_release.controllers[0].values[1])["external-secrets"]["installCRDs"]
    )
    error_message = "Controller readiness and independent CRD ownership must both survive composition."
  }
}

run "runtime_cannot_reenable_controller_installers" {
  command = plan
  module {
    source = "../../terraform/modules/platform"
  }
  variables {
    enabled         = true
    phase           = "workloads"
    workload_values = ["keda:\n  enabled: true\niis:\n  image: example.invalid/iis@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n"]
  }
  assert {
    condition     = output.release_frontier == ["outsystems-crds-a7be831f3d88df34feeda074", "controllers", "application"]
    error_message = "The runtime frontier must retain both prerequisite releases."
  }
  assert {
    condition = (
      helm_release.workloads[0].wait_for_jobs
      && helm_release.workloads[0].skip_crds
      && !yamldecode(helm_release.workloads[0].values[1])["keda"]["enabled"]
      && !yamldecode(helm_release.workloads[0].values[1])["external-secrets"]["installCRDs"]
    )
    error_message = "Runtime overrides must preserve separate controller and CRD owners."
  }
}

run "changed_crd_bytes_require_review" {
  command = plan
  module {
    source = "../../terraform/modules/platform"
  }
  variables {
    enabled             = true
    crd_manifest_sha256 = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  }
  expect_failures = [terraform_data.bundle]
}

run "runtime_requires_reviewed_values" {
  command = plan
  module {
    source = "../../terraform/modules/platform"
  }
  variables {
    enabled = true
    phase   = "workloads"
  }
  expect_failures = [helm_release.workloads]
}

run "conversion_namespace_requires_matching_compilation" {
  command = plan
  module {
    source = "../../terraform/modules/platform"
  }
  variables {
    enabled   = true
    namespace = "different-core"
  }
  expect_failures = [terraform_data.bundle]
}

run "conversion_service_requires_matching_release" {
  command = plan
  module {
    source = "../../terraform/modules/platform"
  }
  variables {
    enabled       = true
    release_names = { controllers = "different-controller" }
  }
  expect_failures = [terraform_data.bundle]
}

run "changed_bundle_receipt_requires_review" {
  command = plan
  module {
    source = "../../terraform/modules/platform"
  }
  variables {
    enabled           = true
    crd_bundle_sha256 = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  }
  expect_failures = [terraform_data.bundle]
}

run "template_bytes_are_bound_by_the_receipt" {
  command = plan
  module {
    source = "../../terraform/modules/platform"
  }
  variables {
    enabled         = true
    crd_bundle_path = "fixtures/template-drift"
  }
  expect_failures = [terraform_data.bundle]
}

run "unregistered_templates_fail_inventory_admission" {
  command = plan
  module {
    source = "../../terraform/modules/platform"
  }
  variables {
    enabled         = true
    crd_bundle_path = "fixtures/extra-template"
  }
  expect_failures = [terraform_data.bundle]
}

run "one_retained_namespace_owner_uses_effective_workload_identities" {
  command = plan
  module {
    source = "../../terraform/modules/platform"
  }
  variables {
    enabled     = true
    phase       = "workloads"
    controllers = { kafka = true, cache = true }
    workload_values = [<<-YAML
      namespaces:
        iis: synthetic-app
        sql: synthetic-data
      network:
        generatorNamespace: synthetic-load
      load:
        enabled: true
      YAML
    ]
  }
  assert {
    condition = (
      yamldecode(helm_release.controllers[0].values[1]).namespaces.create
      && yamldecode(helm_release.controllers[0].values[1]).namespaces.iis == "synthetic-app"
      && yamldecode(helm_release.controllers[0].values[1]).namespaces.sql == "synthetic-data"
      && yamldecode(helm_release.controllers[0].values[1]).namespaces.includeGenerator
      && yamldecode(helm_release.controllers[0].values[1]).network.generatorNamespace == "synthetic-load"
      && !yamldecode(helm_release.controllers[0].values[1]).load.enabled
      && yamldecode(helm_release.controllers[0].values[1])["strimzi-kafka-operator"].watchNamespaces == ["synthetic-app"]
      && yamldecode(helm_release.controllers[0].values[1])["dragonfly-operator"].watchNamespaces == "synthetic-app"
      && !yamldecode(helm_release.workloads[0].values[1]).namespaces.create
    )
    error_message = "Controller phase owns exactly configured namespaces before namespace-scoped operator roles; workloads and load jobs cannot compete with that owner."
  }
}

run "controller_namespace_choices_also_reach_the_application" {
  command = plan
  module {
    source = "../../terraform/modules/platform"
  }
  variables {
    enabled = true
    phase   = "workloads"
    controller_values = [<<-YAML
      namespaces:
        iis: controller-app
        sql: controller-data
        includeGenerator: true
      network:
        generatorNamespace: controller-load
      YAML
    ]
    workload_values = ["iis:\n  image: example.invalid/iis@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n"]
  }
  assert {
    condition = (
      yamldecode(helm_release.workloads[0].values[1]).namespaces.iis == "controller-app"
      && yamldecode(helm_release.workloads[0].values[1]).namespaces.sql == "controller-data"
      && yamldecode(helm_release.workloads[0].values[1]).namespaces.includeGenerator
      && !yamldecode(helm_release.workloads[0].values[1]).namespaces.create
      && yamldecode(helm_release.workloads[0].values[1]).network.generatorNamespace == "controller-load"
    )
    error_message = "Both phases must use the same layered namespace identities, including values selected in the controller layer."
  }
}
