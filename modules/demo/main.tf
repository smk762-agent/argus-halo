resource "hcloud_server" "demo" {
  name         = "${var.project}-demo"
  server_type  = var.server_type
  image        = var.image
  location     = var.location
  ssh_keys     = var.ssh_key_ids
  firewall_ids = [hcloud_firewall.demo.id]

  network {
    network_id = var.network_id
    ip         = var.private_ip
  }

  user_data = templatefile("${path.module}/cloud-init.yaml.tftpl", {
    domain                = var.domain
    curator_scan_root     = var.curator_scan_root
    curator_export_root   = var.curator_export_root
    tape_dump_url         = var.tape_dump_url
    quarry_home           = var.quarry_home
    forge_export_root     = var.forge_export_root
    proof_home            = var.proof_home
    lens_caption_base_url = var.lens_caption_base_url
    lens_caption_model    = var.lens_caption_model
    lens_caption_api_key  = var.lens_caption_api_key
    lens_api_token        = var.lens_api_token
    curator_api_token     = var.curator_api_token
    forge_api_token       = var.forge_api_token
    stack_tarball_url     = var.stack_tarball_url
  })

  labels = {
    project = var.project
    tier    = "demo"
  }
}

# This box is the one on the internet. Assume it will be probed.
resource "hcloud_firewall" "demo" {
  name = "${var.project}-demo"

  rule {
    direction  = "in"
    protocol   = "tcp"
    port       = "22"
    source_ips = [var.admin_ip]
  }

  rule {
    direction  = "in"
    protocol   = "tcp"
    port       = "80"
    source_ips = ["0.0.0.0/0", "::/0"]
  }

  rule {
    direction  = "in"
    protocol   = "tcp"
    port       = "443"
    source_ips = ["0.0.0.0/0", "::/0"]
  }
}
