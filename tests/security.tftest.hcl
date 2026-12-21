# Plans the whole configuration against mocked providers: no credentials, no
# network, nothing created. Each run pins a property the README claims.

mock_provider "hcloud" {
  # Provider ids are numeric strings; the mock default is random text.
  mock_resource "hcloud_network" {
    defaults = { id = "1001" }
  }
  mock_resource "hcloud_firewall" {
    defaults = { id = "2001" }
  }
  mock_resource "hcloud_ssh_key" {
    defaults = { id = "3001" }
  }
}

override_module {
  target  = module.stock
  outputs = { available_server_types = ["cx23", "cx33"] }
}

mock_provider "cloudflare" {}
mock_provider "random" {}

variables {
  hcloud_token          = "test"
  cloudflare_api_token  = "test"
  cloudflare_account_id = "00000000000000000000000000000000"
  cloudflare_zone_id    = "00000000000000000000000000000000"
  ssh_public_key        = "ssh-ed25519 AAAA test"
  admin_ip              = "203.0.113.9/32"
  domain                = "stack.example.com"
}

run "core_exposes_no_data_ports" {
  command = plan

  assert {
    condition     = toset(module.core.open_ports) == toset(["22", "3000"])
    error_message = "core may open only SSH and Grafana on its public interface."
  }

  assert {
    condition     = alltrue([for cidr in module.core.allowed_sources : cidr == var.admin_ip])
    error_message = "every public port on core must be scoped to admin_ip."
  }
}

run "demo_opens_web_to_the_world_and_ssh_to_admin" {
  command = plan

  assert {
    condition     = toset(module.demo.open_ports) == toset(["22", "80", "443"])
    error_message = "the demo tier may open only SSH, HTTP and HTTPS."
  }

  assert {
    condition     = toset(module.demo.ssh_sources) == toset([var.admin_ip])
    error_message = "SSH on the demo tier must be scoped to admin_ip."
  }
}

run "edge_is_proxied_with_strict_tls" {
  command = plan

  assert {
    condition     = cloudflare_dns_record.demo.proxied && cloudflare_dns_record.demo.ttl == 1
    error_message = "the origin address must stay behind Cloudflare's proxy."
  }

  assert {
    condition     = cloudflare_zone_setting.ssl.value == "strict"
    error_message = "the zone must validate the origin certificate."
  }
}

run "metered_paths_are_rate_limited" {
  command = plan

  assert {
    condition = alltrue([
      for path in ["/api/lens/caption", "/api/curator/scan", "/api/curator/upload"] :
      strcontains(cloudflare_ruleset.demo_ratelimit.rules[0].expression, "\"${path}\"")
    ])
    error_message = "a metered path dropped out of the rate limit."
  }

  assert {
    condition     = !strcontains(cloudflare_ruleset.demo_ratelimit.rules[0].expression, "/api/csp-reports")
    error_message = "the report sink must not share the caption/scan/upload counter."
  }

  assert {
    condition     = strcontains(cloudflare_ruleset.demo_ratelimit.rules[0].expression, "//")
    error_message = "doubled slashes must be in the rate-limit expression; Caddy still routes them."
  }

  assert {
    condition     = cloudflare_ruleset.demo_ratelimit.rules[0].action == "block"
    error_message = "the rate limit must block."
  }

  assert {
    condition = (
      cloudflare_ruleset.demo_ratelimit.rules[0].ratelimit.period == 10 &&
      cloudflare_ruleset.demo_ratelimit.rules[0].ratelimit.mitigation_timeout == 10
    )
    error_message = "Cloudflare's free plan only accepts a 10 s rate-limit period and block."
  }
}

run "admin_ip_open_to_the_world_is_rejected" {
  command = plan
  variables { admin_ip = "0.0.0.0/0" }
  expect_failures = [var.admin_ip]
}

run "admin_ip_a_broad_ipv6_prefix_is_rejected" {
  command = plan
  variables { admin_ip = "2001:db8::/32" }
  expect_failures = [var.admin_ip]
}

run "admin_ip_a_slash_8_is_rejected" {
  command = plan
  variables { admin_ip = "10.0.0.0/8" }
  expect_failures = [var.admin_ip]
}

run "admin_ip_a_slash_24_is_accepted" {
  command = plan
  variables { admin_ip = "203.0.113.0/24" }

  assert {
    condition     = toset(module.demo.ssh_sources) == toset(["203.0.113.0/24"])
    error_message = "a /24 admin network is a specific admin range and must plan."
  }
}

run "admin_ip_without_a_prefix_is_rejected" {
  command = plan
  variables { admin_ip = "203.0.113.9" }
  expect_failures = [var.admin_ip]
}

run "unavailable_server_type_fails_the_plan" {
  command = plan
  variables { server_type = "cx11" }
  expect_failures = [data.hcloud_location.target]
}

run "unavailable_server_type_only_warns_without_check_stock" {
  command = plan
  variables {
    server_type = "cx11"
    check_stock = false
  }
  expect_failures = [check.stock]
}

run "quoted_caption_key_is_rejected" {
  command = plan
  variables { lens_caption_api_key = "it's" }
  expect_failures = [var.lens_caption_api_key]
}

run "project_page_hostname_is_rejected" {
  command = plan
  variables {
    domain = "halo.dragonhound.dev"
  }
  expect_failures = [var.domain]
}

run "expired_tape_url_warns" {
  command = plan
  variables {
    tape_dump_url = "https://example.com/t?X-Amz-Date=20200101T000000Z&X-Amz-Expires=604800&X-Amz-Signature=0"
  }
  expect_failures = [check.tape_url_fresh]
}

run "fresh_tape_url_is_quiet" {
  command = plan
  variables {
    tape_dump_url = "https://example.com/t?X-Amz-Date=20990101T000000Z&X-Amz-Expires=604800&X-Amz-Signature=0"
  }
}

run "stable_tape_url_is_quiet" {
  command = plan
  variables {
    tape_dump_url = "https://example.com/tape.tar.zst"
  }
}
