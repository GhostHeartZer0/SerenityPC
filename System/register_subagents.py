import json, os, sys
from System.serenity_mail_courier import SerenityMailCrypto, SerenityMailboxVault

subs = [
    (1, 'subagent_lvl1', 'The Speedy', 'http://127.0.0.1:8001/mcp'),
    (2, 'subagent_lvl2', 'The Helper / Searcher', 'http://127.0.0.1:8002/mcp'),
    (3, 'subagent_lvl3', 'Collaborator', 'http://127.0.0.1:8003/mcp'),
    (4, 'subagent_lvl4', 'The Confidant', 'http://127.0.0.1:8004/mcp'),
    (5, 'subagent_lvl5', 'The Brains / Sage', 'http://127.0.0.1:8005/mcp')
]

kps = {pid: SerenityMailCrypto.generate_identity_keypair() for _, pid, _, _ in subs}

db_paths = [
    os.path.abspath(r'Users\GhostHeartZer0\serenity_mailbox.db'),
    os.path.abspath(r'..\Environment M\Users\GhostHeartZer0\serenity_mailbox.db')
]

for db in db_paths:
    if os.path.exists(db):
        vault = SerenityMailboxVault(db_path=db)
        for lvl, pid, name, ep in subs:
            kps_data = kps[pid]
            vault.register_peer(
                peer_id=pid, 
                display_name=name, 
                app_edition=f'SerenityPC-Lvl{lvl}', 
                endpoint_url=ep, 
                x25519_public_hex=kps_data['x25519_public_hex'], 
                ed25519_public_hex=kps_data['ed25519_public_hex'], 
                fingerprint=kps_data.get('fp_v2') or kps_data.get('fingerprint',''), 
                trust_status='trusted', 
                kem_mlkem768_public_b64u=kps_data.get('kem_mlkem768_public_b64u',''), 
                sig_mldsa65_public_b64u=kps_data.get('sig_mldsa65_public_b64u',''), 
                fp_v2=kps_data.get('fp_v2') or kps_data.get('fingerprint','')
                )
                
            config_paths = [
                os.path.abspath(r'System\config.json'),
                os.path.abspath(r'..\Environment M\System\config.json')
                ]
            for cp in config_paths:
                if os.path.exists(cp):
                    with open(cp, 'r', encoding='utf-8') as f:
                        cfg = json.load(f)
                        endpoints = cfg.setdefault('subagent_endpoints', {})
                        for lvl, pid, _, ep in subs:
                            endpoints[str(lvl)] = ep
                            endpoints[pid] = ep
                        with open(cp, 'w', encoding='utf-8') as f:
                            json.dump(cfg, f, indent=4)
                        print("Subagent registration and configuration update complete.")
