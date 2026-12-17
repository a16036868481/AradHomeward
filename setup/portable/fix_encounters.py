"""Reproducible encounter corrections on the two preview.78 classic PVFs.

Only the reviewed resource keys below may be re-encrypted. Keep the original
entry sizes, native/compatibility split, room/object IDs and save schema.
"""
import re

from fix_odesa import CLIENT, SERVER, LIBRARY, digest
from fix_stalls import build_overlay, fit
from pvf_overlay import write_legacy_entries, sync_pin

BASE = {
    CLIENT: 'ce4f1685da58f9e055d2ea52d4cd796a166d223177fd37f86c86bfd9e8318b52',
    SERVER: '44d460f89f8edf64ec5ceb80ba1eb839cafb2be69dd59942b76f1c6f75b712a5',
    LIBRARY: 'd7565314930b16812be88a90c0e14473d4bb7799f77ad5b20a302725f99af3e2',
}
RELAY = {}

# The source and expected result digests protect against partial or repeated edits.
# Operations below are ordered (expected count, old bytes, new bytes) triples.
# Compiled patterns are reserved for whole disabled blocks or optional layers.
TARGETS = {
    # Restore the missing fallback action, selector bounds and action list terminator.
    'monster/newmonsters/blood_an/goblin_chariot2/goblin_chariot2.mob': (
        '2ce299de235165b0682521f80be4bf1466b6ba57653e5bde431243de080d358c',
        '127fb45bac50b8203bff96b0eb9e8e67099993fcfe0ed3f006a10e871c090058', (
            (4, b'ai/Action.ai', b'ai/Event.ai'),
        )),
    'monster/newmonsters/cartel/westcoast/rod_boss/rod_boss.a12legacy.mob': (
        '313c91ce0f503f7ee8be61e687849f6242b3aa00d4223bfc6b388ac400e4e70c',
        '7814be969dd8caede9914c8fe9ff10adaf25f10b361345731e5120ebdaeeb39d', (
            (1, b'[/cooltime]', b'[/cooltime]\r\n[etc action]\r\n`action/gloom.act`\r\n[/etc action]'),
        )),
    'monster/newmonsters/goblin/event_goblin/wedding_goblin/wedding_goblin.mob': (
        '8b17dc3fcd63ac77b03898269b5734be02347b70ae9ce78bcbfe3f15e32848fa',
        'e897f5c09f9f41397f41ee868e05df227e1f69acd175e6a979cfc39e7bd2f7e6', (
            (4, b'ai/Action.ai', b'ai/Event.ai'),
        )),
    'monster/newmonsters/ranjerus/tempester/tempester.mob': (
        '7290d0b8bd7139f36edb935a17bf24b74881a3a78ac0fb150abd2f97497ceba3',
        'a4e57d211fab6fccff0509acd9b9bff2c1a67a15ec868b4e463e0b23eec4c6c2', (
            (1, b'[/attack motion]', b'[/action list]'),
        )),
    # Keep slot numbers stable when a compatibility animation or AI file never shipped.
    'monster/fighter/nenflower.a12legacy.mob': (
        '478199c5090ea9c3fd0f7f0c3211e2a11e351db454794bcfc10b7f7160bdacc7',
        '961aea2d1fd618e7dd3d16c09fef53c6a8bd83435e149af68daf5af07a427984', (
            (1, b'`Animation/NenFlowerAppearFloor.ani`', b'`Animation/NenFlower/0-Floor.ani`'),
            (1, b'`Animation/NenFlowerAppearFlower.ani`', b'`Animation/NenFlower/0-Flower.ani`'),
            (1, b'`Animation/NenFlowerAppearLight.ani`', b'`Animation/NenFlower/Spark.ani`'),
            (1, b'`Animation/NenFlowerBloomFloor.ani`', b'`Animation/NenFlower/3-Floor.ani`'),
            (1, b'`Animation/NenFlowerBloomFlower.ani`', b'`Animation/NenFlower/3-Flower.ani`'),
            (1, b'`Animation/NenFlowerBloomLight.ani`', b'`Animation/NenFlower/HitStart.ani`'),
        )),
    'monster/new_flydragon/looseseri.a12legacy.mob': (
        'efc7bb43dc629430e8bb88c01316c200f728a646e09c912befedf52a9b4e7b99',
        '2d35c2c82faabf5adff3f15b21fde8d92883fa9b5e07e11c65ff371bde0d4576', (
            (1, b'`LooseSeriAnimation/SpecialAttack.ani`', b'`LooseSeriAnimation/EndofCasting.ani`'),
        )),
    'monster/new_flydragon/serimalion.a12legacy.mob': (
        '22acbea11e211ebebda8cf4fa664f38bb5b4abc39a1ef0e24ba4cb856c4b0d0d',
        '40b82b8723f4d5d0906108abc1116af932db39ea56a1e366d46f3342a0bc7dfa', (
            (1, b'`HarseSeriAnimation/EndofCasting.ani`', b'`LooseSeriAnimation/EndofCasting.ani`'),
        )),
    'monster/newmonsters/crimebuffalo/grim_crimebuffalogeneral/grim_crimebuffalogeneral.mob': (
        'ceccb2f91fd8d22762c60a4525e787b01d9f98293af9e13d42a9bab21e52fcb4',
        'dc1723b7732c1354fea55d9fdaf17c9ec969ae64f806edcb0d654c7b9457a4b4', (
            (1, b'`Action/sit.act`', b'`action/Stay.act`'),
            (4, b'`ai/100.ai`\r\n', b''),
            (4, b'`ai/50.ai`\r\n', b''),
        )),
    'monster/newmonsters/goblin/event_goblin/lv4goblin/lv4goblin_int.mob': (
        '5ff0fd3deafd7a4862020385b0372119c4e517d81fe62712c0819c20a42f44c6',
        'a1f67adf626911b9d852e692752b00a0164971420b32f6bba176050f01757373', (
            (1, b'`AttackInfo/Attack2.atk`', b'`attackinfo/Attack.atk`'),
        )),
    'monster/newmonsters/goblin/event_goblin/lv4goblin/lv4goblin_str.mob': (
        'e40cb3535f3a2416d0055e6e908acdfd3740d5b556fb0227be5b1bddc2430b30',
        'a0fb43680272ddd6146c65f686e8c07f7689bbe4967716fee37d8bd184ef3e55', (
            (1, b'`AttackInfo/Attack2.atk`', b'`attackinfo/Attack.atk`'),
        )),
    'monster/slotor/slotor.a12legacy.mob': (
        '4569c721efc236fca5c10e88263a59c4c56d935c8f1f99d3842b35bfb10e64b8',
        '10a8cf91903a94bd1d02dd6883ce510ae7993099d419bcc27260ed78cebed767', (
            (1, b'`SlotorAnimation/Sit.ani`', b'`slotoranimation/Stay.ani`'),
        )),
    'monster/slotor/slotor.mob': (
        '185befc0b40f0af608275d10ee4c06b8e90eaaa4bd751509883dbc6bce323cb5',
        '46622a84b78d3f8b1faedd11ecd6638abdd37936c52d3839096623dec2b090a8', (
            (1, b'`SlotorAnimation/Sit.ani`', b'`slotoranimation/Stay.ani`'),
        )),
    'monster/villageattacked/shauta.mob': (
        'f40480e9b35161735a07fe48cda27e33e200d56188f5bcbf22eb151a0b3f62eb',
        '9686d6368444f0fcaf98e1be2f28fdfff9a5bf623d31913bcfd4ec007ec05383', (
            (1, b'`TangasAnimation/Tow_Attack1.ani`', b'`tangasanimation/Attack1.ani`'),
        )),
    'monster/villageattacked/tauarmy.mob': (
        'e678639722c8121264f30c0c003bbcf186b5b58d0161ff285a50c1a19f96652a',
        '24efbada92e6a11d240a77f2759874f7ada3ef5de51498e214e944d9775cde4a', (
            (1, b'`ArmyAnimation/Tow_Attack1.ani`', b'`armyanimation/Attack1.ani`'),
        )),
    'monster/villageattacked/tauassaulter.mob': (
        'd6f88ed39c535e50cee451273024e97c007e6f2c5fc1aad7ae78f13458ca57d9',
        'b0c30a26151594aaaa2a968ba777424b53031bc579199d511fbcf8b1ab7f97c9', (
            (1, b'`AssaulterAnimation/Tow_Attack1.ani`', b'`assaulteranimation/Attack1.ani`'),
        )),
    'monster/villageattacked/taubeast.mob': (
        'c1485f2ea2f2a9d1b88b142889a47c02c6753bb072d71c10e20c712f812d9ce5',
        '2cbc7e078af706fec3224e4584a336464dc7030588bcb3811c5d81e759909da0', (
            (1, b'`BeastAnimation/Tow_Attack1.ani`', b'`beastanimation/Attack1.ani`'),
        )),
    'monster/villageattacked/tauguard.mob': (
        '658c148ac8a15f889b6bce18bab8a77b70a018f6421d65309dc628480acb6571',
        '3fab95a1ebc44567ec03f40a09b3d11880d61164e614845977d83734323dc445', (
            (1, b'`GuardAnimation/Tow_Attack1.ani`', b'`guardanimation/Attack1.ani`'),
        )),
    'monster/zealot/evangelistofdawn.a12legacy.mob': (
        '2d7729b622e7bc2a1d74ebd501a6c633e32ad5f3c84a85c82795acd40eaa3554',
        '643b67202e6a34327c88dfb31b0be96ce6af62d58c6c836c1b7924a3672bc3bc', (
            (1, b'`DawnAni/Repair.ani`', b'`dawnani/Throw.ani`'),
        )),
    'monster/zealot/evangelistofdawn.mob': (
        '9fcd90961220168e69c6e01088ea9c884cfd8394cf038d4126d6028d743dab03',
        '0b3d19b485e4ee3d452d9565b953f18a1b5cdd196a957cf92bec390a5c086133', (
            (1, b'`DawnAni/Repair.ani`', b'`dawnani/Throw.ani`'),
        )),
    'monster/zealot/evangelistofdawn_grim.mob': (
        'b2bf92d3406174e6648b02c6728890ec756a505c4e134e847c91e36e604b9497',
        '339a8b712c67495f5e3216668b6b570bdf9d12a91af6c152fa0dbe379b0d8d7a', (
            (1, b'`DawnAni/Repair.ani`', b'`dawnani/Throw.ani`'),
        )),
    # Skip disabled summon / effect IDs without skipping the actor motion.
    'monster/newmonsters/cartel/cypher/cypherobject/action/phaseout.act': (
        '58eae1de95de693b644092b166a1cb5f9933f2b63fd4df75541ecf910787e019',
        'f68b35dce75d3ba191c207e5fec305134af58be68103053d639682480e1f0c7d', (
            (1, re.compile(rb'\[TRIGGER\].*\Z', re.S | re.I), b''),
        )),
    'monster/newmonsters/crimebuffalo/grim_crimebuffalogeneral/action/laugh.act': (
        'ddd5761c39023507f6abbd471a86a016e1462e9345db70204481aa4f0e539bc1',
        '7e8b32b7c84a1aa24c22531fa0b90ca0c100e9a6739cbe8559e88c5a5fae9a46', (
            (1, re.compile(rb'\[TRIGGER\].*\Z', re.S | re.I), b''),
        )),
    # Reconnect actor clips. Only drop optional layers that have no usable local asset.
    'monster/newmonsters/aradman/grim_crazy_n/action/sit.act': (
        'cd75b66269733a9ba08ee538edb844e9a858d4244a0758b2639afd3177184874',
        'b9915606c995a2c4ff014bf4e1d82fb468b830948687690478860a665f7eece5', (
            (1, re.compile(rb'\[SUB ANI\].*?\[/SUB ANI\]', re.S | re.I), b''),
        )),
    'monster/newmonsters/bantu/_rabbitmedusa/action/rangeattack.act': (
        'c904aba4f9a928b2cf954d087af58b836ca179e6bc523a0d017bfe4a0f275b26',
        '6711bf73bb73ecf5e36b07eb00f9abce0103d1a0c1800b9fa1df2bb9f53931bf', (
            (1, re.compile(rb'\[SUB ANI\].*?\[/SUB ANI\]', re.S | re.I), b''),
        )),
    'monster/newmonsters/event/event_atgunner_balloons/action/_die.act': (
        'e9585f9016c9ada7924194a18d7e730ef9a175db298d3abaa3db77fd320c55f4',
        '497cccbeb44aa6d5fba8556186771a82a6d193514d9e615e9ce5365ff4935ac3', (
            (1, b'`../Animation/_Die.ani`', b'`../Animation/_Here_Damage1.ani`'),
        )),
    'monster/newmonsters/event/event_atgunner_balloons/action/_move.act': (
        'a85b8023c3c72b4f004a94a01fceb0616c23e0a453ff97a3daf0d960b31a42be',
        '0ed11961c7fa7fd17cf8c6629f9bbed023d98aa08aa39926ac65d030be9e14e0', (
            (1, b'`../Animation/_Stay.ani`', b'`../Animation/_Here_Stay.ani`'),
            (1, b'[/MOTION]\r\n\r\n', b'[/MOTION]'),
        )),
    'monster/newmonsters/gbl/cocoon/action/cast6.act': (
        'f91b4a96d25deaf38fb9fbd7c7b30d77ad40ac9386181435ac59525d54dfec24',
        'f294c77c2abff46b59d6c2579c81babc8060a6cc7a15781415829e77a345caca', (
            (1, b'`../Particle/WaveAttack.ptl`', b'``'),
        )),
    'monster/newmonsters/goblinkingdom/bomb_thrower/action/shootbrick.act': (
        '96ca6e606a5f688101fef21859d12e59037e4f70616b0c6b25c74e42bb75a3e5',
        '261a82da4ccc7b4656c8d4cb7c927e63b0850b9bc6d2018b9f4fb0f5fd24c66f', (
            (1, re.compile(rb'\[SUB ANI\].*?\[/SUB ANI\]', re.S | re.I), b''),
        )),
    'monster/newmonsters/goblinkingdom/bomb_thrower/action/shootladder.act': (
        '164bdc763162bdbf67f84ee2961e5486a22b2c7028763aba2449f290f1c50cb0',
        '368d22b5b08d43878a46f89886a143a0bb7cd6a9d94c9828ec4b58223b6e079e', (
            (1, b'`../animation/Whisker/ShootLadder.ani`',
             b'`../../../cartel/westcoast/junk_thrower/animation/whisker/shootladder.ani`'),
            (1, b'`../animation/Top/ShootLadder.ani`',
             b'`../../../cartel/westcoast/junk_thrower/animation/top/shootladder.ani`'),
        )),
    'monster/newmonsters/goblinkingdom/bomb_thrower/action/shootnipper.act': (
        'fdfd92275c9c1bcd886290a762e15174124a65aa0290ce64af8f09514bda6020',
        '4fdf871448e30d5dff99179aef2fcbb90bba98cc1fe1f6d842d292a32b239e1c', (
            (1, re.compile(rb'\[SUB ANI\].*?\[/SUB ANI\]', re.S | re.I), b''),
        )),
    'monster/newmonsters/heaven/gt9600/action/stomping.act': (
        '1edfb8a894abc9dbcbc56731e8784725da2029276fcab190669aaee390c74302',
        '456f830388df5675468442873df5d0a64cfd5e1ee09d1225f63a2b23d282c061', (
            (1, b'`../Particle/SlaveofSirocoManShockWave.ptl`',
             b'`../../../dragon/scasa/particle/slaveofsirocomanshockwave.ptl`'),
        )),
    'monster/newmonsters/silverspoon/crazyman/action/surprise2.act': (
        '1ce9c9f918d4c73a4e0f1fe33a88468942d732cdb09217b13344d57b9e66e490',
        '13521ca6ac3688f27cf216dca54ae4e89837e1fb3a3d92ea2e1ab73f6be28889', (
            (6, b'`../../../EventBak/particle/pop2.ptl`', b'`../../../eventbak/particle/pop.ptl`'),
        )),
    'passiveobject/actionobject/monster/gt9600/action/missile.act': (
        '98e0c060b99793dc1be1dfb1e2d60e2de73dc333c57b54d38e5dee84578dbed1',
        'ba012dff6bf025f4a4e3953e541075db4be6678beabcea23f9e2fa26601cf6f7', (
            (1, b'`../particle/dummy.ptl`', b'``'),
        )),
    # Repair broken prop and particle links, leaving object identity and collision untouched.
    'monster/newmonsters/bloodmoon/zetes/particle/thunder.ptl': (
        '5d47413374b4e86d1eac98a3b6973920d2fe0e4a2d079d42ae0aac571154e855',
        '8fc578ef34d565142938e51853f7d78b6f18c4f397597845b915c3526932ef09', (
            (1, b'`../Animation/ThunderBoltParticle1.ani`',
             b'`../../../../../passiveobject/common/animation/thunderboltparticle1.ani`'),
            (1, b'\r\n`../Animation/ThunderBoltParticle2.ani` -1', b''),
        )),
    'monster/newmonsters/ranjerus/jeff/particle/front_smoke.ptl': (
        'ee849058786654c0487e3cb0fe2b3df23b1b41dde901b370cdea1df21dab21af',
        '4f2f43a5c2e8b84906f2dc34f6a39f80e7d94562b98aac35c40f04073524284b', (
            (1, b'`../Animation/Weapon/JeffBazookaSmoke_Fornt.ani`',
             b'`../animation/weapon/jeffbazookasmoke_forntshoot.ani`'),
        )),
    'passiveobject/actionobject/breakableobject/fruitsack_night.obj': (
        '3c2cb99706f96126bd969d8c2409c1c4369b7d716a4b86c5997fddc1059d4af1',
        'ee8bde4bc5abe793c39e0b812b15ed0fffce61c488a57f98f173f14200980454', (
            (1, b'`Particle/fruitsacknight_particle.ptl`', b'`Particle/FruitNight_Particle.ptl`'),
        )),
    'passiveobject/actionobject/breakableobject/particle/fruitsack2_particle.ptl': (
        'a7b7461d01b9269b27d7df412e514f142a44a81a51b82593bf5364970c2cd617',
        'd6b18ad98ba653c4d68f7da0ed0ae22d1c029a82d9236cae48750861522ad674', (
            (1, b'`../Animation/fruitsack2_particle0.ani`', b'`../animation/fruitsack2_particle.ani`'),
            (1, b'`../Animation/fruitsack2_particle1.ani`', b'`../animation/fruitsack2_particle.ani`'),
            (1, b'`../Animation/fruitsack2_particle2.ani`', b'`../animation/fruitsack2_particle.ani`'),
        )),
    'passiveobject/actionobject/breakableobject/particle/jail_particle.ptl': (
        '148926c8da5d29bc774364fd11943b940c646f24ec34a8551db6f767b68283a3',
        '22c8d65f3bd5bf7971f01bb7529e7436c7498d9b52a18d5e9e6120665c7279da', (
            (1, b'`../Animation/jail_pltcle1.ani`', b'`../animation/jail_particle1.ani`'),
            (1, b'`../Animation/jail_pltcle2.ani`', b'`../animation/jail_particle2.ani`'),
            (1, b'`../Animation/jail_pltcle3.ani`', b'`../animation/jail_particle3.ani`'),
        )),
    'passiveobject/actionobject/breakableobject/particle/smalllamp_particle.ptl': (
        '735b9405b8fbfdc86ea7031ecafdac0d9c8dc253ee746deb3e7e54c9c7f70388',
        'aaf4da79b1bb428f93308c83e58865cad6bba6b13387e9e56301b502c0107bb3', (
            (1, b'`../Animation/smalllamp_particle0.ani`', b'`../animation/smalllamp_particle.ani`'),
            (1, b'`../Animation/smalllamp_particle1.ani`', b'`../animation/smalllamp_particle.ani`'),
            (1, b'`../Animation/smalllamp_particle2.ani`', b'`../animation/smalllamp_particle.ani`'),
        )),
    'passiveobject/actionobject/breakableobject/particle/smalllampnight_particle.ptl': (
        '7e8c1256f4242b1512db4379522eaec7765a32a3d07ab5bc8f9042d3b7277bc5',
        '4576a1ddfee49d933438a7ea421d52a09dadc408542e7f49707377dae8da2ab1', (
            (3, b'`../Animation/smalllampnight_particle.ani`', b'`../animation/smalllampnaght_particle.ani`'),
        )),
    'passiveobject/actionobject/breakableobject/particle/totem_particle.ptl': (
        '9a07822c819afd5c828a5809487cf70bbbd6b77f7ba687b8f8e5a94affcd4b22',
        '43a5084a6b46971a581721f563f3245943bb4c02eb0036feb85be981dd8f3adc', (
            (1, b'`../Animation/totem_pltcle0.ani`', b'`../animation/totem_particle0.ani`'),
            (1, b'`../Animation/totem_pltcle1.ani`', b'`../animation/totem_particle1.ani`'),
            (1, b'`../Animation/totem_pltcle2.ani`', b'`../animation/totem_particle2.ani`'),
            (1, b'`../Animation/totem_pltcle3.ani`', b'`../animation/totem_particle3.ani`'),
            (1, b'`../Animation/totem_pltcle4.ani`', b'`../animation/totem_particle4.ani`'),
            (1, b'`../Animation/totem_pltcle5.ani`', b'`../animation/totem_particle5.ani`'),
        )),
    'passiveobject/actionobject/monster/roket/particle/bossmissilesmog.ptl': (
        '7c74fe2ae892bb878865beb608e060b6f396cf5f8879b36dfd0003ed72e799b2',
        '7263254673dd291323d596e059e6957b6f9e32fe4dfea0145fe1d897886624c4', (
            (1, b'`../Animation/BossMissileSmog.ani`', b'`../../animation/bossmissilesmog.ani`'),
            (1, b'[/object]`', b'[/object]'),
        )),
    'passiveobject/actionobject/monster/roket/particle/dropbombfiredestroy.ptl': (
        '88a8f9e1088fa32faf3563071a350a34e8e43633ec32716bc10fa3e0b2493531',
        '449f386b19ec883897517e12224472731046ae22a9a4253e9daef150ee37e763', (
            (4, b'`../Animation/DropBombDestroy.ani`', b'`../../animation/dropbombdestroy.ani`'),
            (1, b'`../Animation/DropBombFireDestroy1.ani`', b'`../../animation/dropbombfiredestroy1.ani`'),
            (1, b'`../Animation/DropBombFireDestroy2.ani`', b'`../../animation/dropbombfiredestroy2.ani`'),
            (1, b'`../Animation/DropBombFireDestroy3.ani`', b'`../../animation/dropbombfiredestroy3.ani`'),
            (1, b'`../Animation/DropBombFireDestroy4.ani`', b'`../../animation/dropbombfiredestroy4.ani`'),
            (2, b'`../../animation/dropbombdestroy.ani` -1\r\n`../../animation/dropbombdestroy.ani` -1\r\n',
             b'`../../animation/dropbombdestroy.ani` -1\r\n'),
        )),
    'passiveobject/actionobject/obstacle/altar.obj': (
        '51ec7a96e17f4bc578abe75beaa5ff1cbc221c70ddfc2785fc6d7bee4ac3a822',
        '463cfafaaeec4930df15b84cbc18fca26c173f17061a24e90068ffabd4229144', (
            (1, b'`Animation/Altar4.ani`', b'`Animation/Altar.ani`'),
        )),
    'passiveobject/mapobject/trap/particle/spidercavespiderspawndestroy.ptl': (
        'a6bc6b3d24bb557875cdf33d8c9aa0b4216f944835d8d372537385b1f488388a',
        'c983f3f2c8b9bce5944e95090e27e8d4c84c120c750b5c25c87bdcd414e3aa18', (
            (1, b'`../Animation/ShallowKeepCoffinParticle1.ani`',
             b'`../../breakableobject/animation/shallowkeepcoffinparticle1.ani`'),
            (1, b'`../Animation/ShallowKeepCoffinParticle2.ani`',
             b'`../../breakableobject/animation/shallowkeepcoffinparticle2.ani`'),
            (1, b'`../Animation/ShallowKeepCoffinParticle3.ani`',
             b'`../../breakableobject/animation/shallowkeepcoffinparticle3.ani`'),
            (1, b'`../Animation/ShallowKeepCoffinParticle4.ani`',
             b'`../../breakableobject/animation/shallowkeepcoffinparticle4.ani`'),
        )),
    # Close control blocks before entering the next trigger. Preserve trigger enable commands.
    'monster/newmonsters/dog/doberman/action/ready.act': (
        'f2467c07f0a9c2bc3f93c0def9a4223e11d1be3b981aa96e3493376a6930b5b3',
        'e82097b418875a4d216b5b54e989d882f3caa3d3cc33d7f4ea83975a76289516', (
            (1, b'[NOW]', b'[NOW]\r\n[/BEHAVIOR]'),
            (1, b'[MOTION]\r\n\t', b'[MOTION] '),
            (1, b'[TRIGGER]\r\n\t', b'[TRIGGER] '),
            (1, b'[BEHAVIOR]\r\n\t', b'[BEHAVIOR] '),
            (2, b'\r\n\r\n', b'\r\n'),
            (1, b'\r\n[/MOTION]', b' [/MOTION]'),
            (1, b'\r\n\t[DO BEHAVIOR]', b' [DO BEHAVIOR]'),
        )),
    'monster/newmonsters/dog/dreckdog/action/ready.act': (
        'f2467c07f0a9c2bc3f93c0def9a4223e11d1be3b981aa96e3493376a6930b5b3',
        'e82097b418875a4d216b5b54e989d882f3caa3d3cc33d7f4ea83975a76289516', (
            (1, b'[NOW]', b'[NOW]\r\n[/BEHAVIOR]'),
            (1, b'[MOTION]\r\n\t', b'[MOTION] '),
            (1, b'[TRIGGER]\r\n\t', b'[TRIGGER] '),
            (1, b'[BEHAVIOR]\r\n\t', b'[BEHAVIOR] '),
            (2, b'\r\n\r\n', b'\r\n'),
            (1, b'\r\n[/MOTION]', b' [/MOTION]'),
            (1, b'\r\n\t[DO BEHAVIOR]', b' [DO BEHAVIOR]'),
        )),
    'monster/newmonsters/golem/ricubaby/action/bomb.act': (
        '4c13345e327e2709eec9b9cb4cad8c78963b54ff882fe01f7d453b06fbe09336',
        'd1ef4d2da23445b8d7904a2b62814db7f91e4c9f9acdeeb4928e20b53bc74968', (
            (1, b'[/BEHVIOR]', b'[/BEHAVIOR]'),
        )),
    'monster/newmonsters/silverspoon/silversmallmana/action/move1.act': (
        'd686a50958a8617dd376ce28a920fa0d0a162259b29a6b9e5fa8bccb560836fe',
        '9e275de3da5f0067d6f3a4738f2bbc41a606ca026b91eb45ee5016ffc3a77cd6', (
            (1, b'[OFF]\r\n[BEHAVIOR]', b'[OFF]\r\n[/BEHAVIOR]'),
        )),
    'monster/newmonsters/silverspoon/silversmallmana/action/move2.act': (
        '41bb378521425f291f3caf78d496ed369f3fdaed282bb17e5869c125df3bed0a',
        '7246eabff9113af57cd8f01f7b1d152b5ceb2b942349fa00383cb9a32981ffc7', (
            (1, b'[OFF]\r\n[BEHAVIOR]', b'[OFF]\r\n[/BEHAVIOR]'),
        )),
    'monster/newmonsters/silverspoon/silversmallmanc/action/move1.act': (
        '98c7f7873c8d02f02f4ed215d2c6c609ffaee1fe1c0ef2b8a1d5e3ee140bca22',
        '97f3e95ae7a6c7cf45187438ed8d15ce474b3c29fd13b88238b11581a11973df', (
            (1, b'[OFF]\r\n[BEHAVIOR]', b'[OFF]\r\n[/BEHAVIOR]'),
        )),
    'monster/newmonsters/silverspoon/silversmallmanc/action/move2.act': (
        '06a2af65bf9b9133f127b317cb75fe847562846b95932ab371afa4696e1435ed',
        'b718780d4a9c17e884c515325084ae674f3b333c577ea42dabed287cb02f31c3', (
            (1, b'[OFF]\r\n[BEHAVIOR]', b'[OFF]\r\n[/BEHAVIOR]'),
        )),
    'monster/newmonsters/silverspoon/silversmallmanc/action/move3.act': (
        '3112c1d335aef911856d622dc1f5cc3036fd22592de623aa746996850a45d52b',
        'e0511b60a3062ca877831d2d1b380428d9f198701a7ba233ab40dcf6cbad4158', (
            (1, b'[OFF]\r\n[BEHAVIOR]', b'[OFF]\r\n[/BEHAVIOR]'),
        )),
    'monster/newmonsters/silverspoon/silversmallmanc/action/move4.act': (
        '9e690761fdd3c6c6e60db8064a569ba0168c4165f5bd4a170d2802f1d5ae37e1',
        'ad861740c7303b34bdb8c09fa7f3ba7986fd7887098efa10ab692fa8a974a8ca', (
            (1, b'[OFF]\r\n[BEHAVIOR]', b'[OFF]\r\n[/BEHAVIOR]'),
        )),
    'monster/newmonsters/silverspoon/silversmallmanc/action/move5.act': (
        'ef457a8c1916352206e47f300e534da9ae7c9fd189847a88248c1f79c86b0881',
        '7d138a545d24df010e8e95159ce918cb69ce2d60cf9efc926a2f17e5e48b1caa', (
            (1, b'[OFF]\r\n[BEHAVIOR]', b'[OFF]\r\n[/BEHAVIOR]'),
        )),
    'monster/newmonsters/silverspoon/silversmallmanc/action/move6.act': (
        'bea8e5f2215e6b91bd8746b3153e8ccdc745ebc322365ea5fc4c2e31bf9714c4',
        'd079f4e807fe24d4b3a95e0f2791203ed0611396df963621caf43f5d41f99622', (
            (1, b'[OFF]\r\n[BEHAVIOR]', b'[OFF]\r\n[/BEHAVIOR]'),
        )),
    'passiveobject/actionobject/breakableobject/action/scasaegg_fluid.act': (
        'da17e47414bd712cba2c5b8f6b7f1a0457031ba6851351b33cdc6d7e5c0d0028',
        '75faa06d86d8be17d20ebe4cdb46bd1a87c7fdc4a28d91274e49e3d8083a00e1', (
            (2, b'[/TIRGGER]', b'[/TRIGGER]'),
        )),
    'passiveobject/actionobject/spc/_ranjerus/elecbaricate/action/body.act': (
        'e7ecba57383813086cd6fe98dfb98e23d942f2f3a646b859bf9ce7cf15655c9b',
        '26084e55b2c4a2c9b89e4b2d57e9bf0872fd7b09ca2ab6e96f7508b7b3e67ca2', (
            (1, b'[ATTACKRECT] [OFF]\r\n[BEHAVIOR]', b'[ATTACKRECT] [OFF]\r\n[/BEHAVIOR]'),
            (1, b'[=>]', b'[>=]'),
        )),
    'passiveobject/actionobject/spc/_ranjerus/elecbaricate/action/body_attack.act': (
        'ef6f5a18374c10de2b0db150cd9b0b78268bacecf030245f004d6eaeb445df51',
        '60d29850f5f49553606976ec165f9431eea3e8670b9ee08b25d2d3b29b9ec88b', (
            (1, b'[ATTACKRECT] [ON]\r\n[BEHAVIOR]', b'[ATTACKRECT] [ON]\r\n[/BEHAVIOR]'),
        )),
    # Repair zero-based dispatch. LOAD TARGET takes a target key before its behavior ID.
    'monster/newmonsters/aradman/grim_crazy_b/action/attack4.act': (
        '5f273ffa2ca3b65536f613ba25fdbdf8928e6c9f74996171e5fb8013592031e7',
        'b092026a3020ce317b294cc97543bfcf5bc9d4b16a54834fb81c20e8e8a52b67', (
            (1, b'[ME] 2', b'[ME] 0'),
        )),
    'monster/newmonsters/blood_an/agaress/action/casting.act': (
        '1d07fab50a5fa663e2c3e0f45b20bd1d2a0281b5300617580fdb2df87a556b6a',
        '8b0bf407c269e3d9ae47768822ac67da3d17ec83a52608f2040ef9e70ff39ac9', (
            (1, re.compile(rb'\[TRIGGER\](?:(?!\[/TRIGGER\]).)*?\[CHECKUP OBJECT\]\s*13\s*\[/TRIGGER\]', re.S | re.I), b''),
        )),
    'monster/newmonsters/blood_an/agaress/action/casting2.act': (
        '1d07fab50a5fa663e2c3e0f45b20bd1d2a0281b5300617580fdb2df87a556b6a',
        '8b0bf407c269e3d9ae47768822ac67da3d17ec83a52608f2040ef9e70ff39ac9', (
            (1, re.compile(rb'\[TRIGGER\](?:(?!\[/TRIGGER\]).)*?\[CHECKUP OBJECT\]\s*13\s*\[/TRIGGER\]', re.S | re.I), b''),
        )),
    'monster/newmonsters/bwanga/action/stay2.act': (
        'f3fe6163369c3e0f9e199bf73bf633593ca94a35c939f4e994bbc93e690b05d1',
        'bcb370325da3cdc9962def9fe8d9e03886273d4938f93ea4cf62a241669fdc0c', (
            (1, b'[ME] 2', b'[ME] 1'),
        )),
    'monster/newmonsters/cartel/peltshu/action/landing.act': (
        'b1fc5b0ac7be4137ea894dfddd9c1d2153b24433b0f7b201e8f07cc6811c5aa3',
        '530a835a2cd29ee9edeba67a41255f3f508748079e407c94f54d95bc939a5e82', (
            (1, b'[ME] 2', b'[ME] 0'),
            (1, b'[FRAME] 4 4', b'[FRAME] 0 0'),
        )),
    'monster/newmonsters/cartel/silkhat/action/landing.act': (
        'b1fc5b0ac7be4137ea894dfddd9c1d2153b24433b0f7b201e8f07cc6811c5aa3',
        '530a835a2cd29ee9edeba67a41255f3f508748079e407c94f54d95bc939a5e82', (
            (1, b'[ME] 2', b'[ME] 0'),
            (1, b'[FRAME] 4 4', b'[FRAME] 0 0'),
        )),
    'passiveobject/actionobject/common/action/throwstar.act': (
        'f4a0866c168e8f423d460e44cc31f22137c6e144e5c7cc09d86db568409ebaaf',
        'e89feda54f6e3130389c0b4ccc293addc25a9a579e814392a60a295d9f8f7902', (
            (1, b'[ME] 1', b'[ME] 0'),
            (1, b'[ON ATTACKSUCCESS]', b'[LIMIT] 1\r\n[ON ATTACKSUCCESS]'),
        )),
    'passiveobject/actionobject/monster/screamingcave/action/revive2.act': (
        'e146d5b8fcc1889f8157c6a889ca449a11cb48e6d0c9f4f4e028b8c736a242b7',
        'affa8a3ad3a45f8591acd97571d1aa5322b50f1cc8f5fdf0bee77d2c242f75f5', (
            (1, b'[/IS INDEX]\r\n[CHECKED NO] [>] 0\r\n[CHECKUP]',
             b'[/IS INDEX]\r\n\t[/CHECKUP]\r\n[CHECKED NO] [>] 0\r\n'),
            (1, b'[ME] 2', b'[ME] 1'),
        )),
    'passiveobject/actionobject/monster/tarantula/action/tarantula.act': (
        '24163766d9977877a76c60158c41f2ce6f2eeb8bfecf2d3ad1c511b3653241d8',
        '052bcaef46e2727f4d04a5b57ba24d572769d8ad5788b84ae60ed8198ccf38bc', (
            (10, re.compile(rb'(?:(?:\[TRIGGER\]\s*\[FRAME\]\s*(?:[13579]\s+){2}\[DO BEHAVIOR\]\s*\[ME\]\s*1\s*\[/TRIGGER\])|(?:\[DO BEHAVIOR\]\s*\[ME\]\s*1))', re.S | re.I), b''),
        )),
    # Align discrete frame events to the actual base clip. Avoid stacking extra attacks at the end.
    'monster/newmonsters/aradman/grim_aradman/action/casting.act': (
        '5031f2231e189c4ca954a1bc33c6f9db5eb6643b134511c34b014c0da1c191a1',
        '44397743e8bd4b24f935258ddebfa165d1271c718c5516672fb630d1bb72dc96', (
            (1, b'[FRAME] 6 6', b'[FRAME] 5 5'),
        )),
    'monster/newmonsters/aradman/grim_crazy_n/action/casting.act': (
        '73343a21eeb85c5d316191e54d5a983153c50419da8e561d4b55ee0a910ef513',
        '2ecf8e3c50d033a014513dee510094f4ee0ddffc2f4a9e83dbd95959d11a3b86', (
            (1, b'[FRAME] 6 6', b'[FRAME] 5 5'),
        )),
    'monster/newmonsters/cartel/cypher/stoneswarm/action/attacksuccess.act': (
        '5a72a17b3c0b67608d571506eecf580e9a8fd7611c86e0e6cbdea9d91408ab55',
        '2d7f6877f855f8eff5b757ef3f532c8dcb8ce832dc3eba0a043a404a8505d42b', (
            (1, b'[FRAME] 6 8', b'[FRAME] 2 2'),
            (1, b'[FRAME] 9 9', b'[FRAME] 3 3'),
        )),
    'monster/newmonsters/heaven/jena/action/attack2.act': (
        'bc638c1128595c821acb8462b4c19dd8b8fb1276abdbcff722832041ee09a8da',
        '4a3c133c711011a10d41cdb3b2295d651d6d1ff725fc60c22fd7b5059c36f64c', (
            (1, re.compile(rb'\[TRIGGER\]\s*\[FRAME\]\s*6\s+6[^\r\n]*\s*\[DO BEHAVIOR\]\s*\[ME\]\s*0\s*\[/TRIGGER\]', re.S | re.I), b''),
        )),
    'monster/newmonsters/heaven/mechanicgiselle/zx_5_1/action/attack.act': (
        '58cdc805c9908d9e5e8f1987fc912e944368c2f77a201e80bb4c87428883a16c',
        '5e2e26a0c66f0d38507514bb7685c4ecff785392bf4e9364995ba4ff684ebd03', (
            (1, b'[FRAME] 16 16\r\n[DO BEHAVIOR] [ME] 0\r\n[DO BEHAVIOR] [ME] 1',
             b'[FRAME] 16 16\r\n[DO BEHAVIOR] [ME] 1'),
            (1, b'[X AXIS] 100\r\n\t[/SET SPEED]', b'[X AXIS] 0 [Y AXIS] 0\r\n\t[/SET SPEED]'),
            (1, b'[FRAME] 16 16', b'[FRAME] 15 15'),
        )),
    'monster/newmonsters/heaven/mechanicgiselle/zx_5_2/action/attack.act': (
        '58cdc805c9908d9e5e8f1987fc912e944368c2f77a201e80bb4c87428883a16c',
        '5e2e26a0c66f0d38507514bb7685c4ecff785392bf4e9364995ba4ff684ebd03', (
            (1, b'[FRAME] 16 16\r\n[DO BEHAVIOR] [ME] 0\r\n[DO BEHAVIOR] [ME] 1',
             b'[FRAME] 16 16\r\n[DO BEHAVIOR] [ME] 1'),
            (1, b'[X AXIS] 100\r\n\t[/SET SPEED]', b'[X AXIS] 0 [Y AXIS] 0\r\n\t[/SET SPEED]'),
            (1, b'[FRAME] 16 16', b'[FRAME] 15 15'),
        )),
    'monster/newmonsters/heaven/mechanicgiselle/zx_5_3/action/attack.act': (
        '58cdc805c9908d9e5e8f1987fc912e944368c2f77a201e80bb4c87428883a16c',
        '5e2e26a0c66f0d38507514bb7685c4ecff785392bf4e9364995ba4ff684ebd03', (
            (1, b'[FRAME] 16 16\r\n[DO BEHAVIOR] [ME] 0\r\n[DO BEHAVIOR] [ME] 1',
             b'[FRAME] 16 16\r\n[DO BEHAVIOR] [ME] 1'),
            (1, b'[X AXIS] 100\r\n\t[/SET SPEED]', b'[X AXIS] 0 [Y AXIS] 0\r\n\t[/SET SPEED]'),
            (1, b'[FRAME] 16 16', b'[FRAME] 15 15'),
        )),
    'monster/newmonsters/heaven/mechanicgiselle/zx_5_4/action/attack.act': (
        '58cdc805c9908d9e5e8f1987fc912e944368c2f77a201e80bb4c87428883a16c',
        '5e2e26a0c66f0d38507514bb7685c4ecff785392bf4e9364995ba4ff684ebd03', (
            (1, b'[FRAME] 16 16\r\n[DO BEHAVIOR] [ME] 0\r\n[DO BEHAVIOR] [ME] 1',
             b'[FRAME] 16 16\r\n[DO BEHAVIOR] [ME] 1'),
            (1, b'[X AXIS] 100\r\n\t[/SET SPEED]', b'[X AXIS] 0 [Y AXIS] 0\r\n\t[/SET SPEED]'),
            (1, b'[FRAME] 16 16', b'[FRAME] 15 15'),
        )),
    'monster/newmonsters/heaven/mechanicgiselle/zx_5_gamma/action/casting1.act': (
        '2ffb54a61129429b23e901fe12d2896e445b89c80f476464442b92cb5cae8bbf',
        'a4267a20daefaa12e004b787383275ac8831a931fac7bd5a2adfabecd6d41726', (
            (1, b'[FRAME] 16 16\r\n[DO BEHAVIOR] [ME] 0\r\n[DO BEHAVIOR] [ME] 1',
             b'[FRAME] 16 16\r\n[DO BEHAVIOR] [ME] 1'),
            (1, b'[X AXIS] 100\r\n\t[/SET SPEED]', b'[X AXIS] 0 [Y AXIS] 0\r\n\t[/SET SPEED]'),
            (1, b'[FRAME] 16 16', b'[FRAME] 13 13'),
        )),
    'monster/newmonsters/heaven/mechanicgiselle/zx_99/action/attack1.act': (
        '6d09510cb16f886a1043b01771afdb41513ad15670785ee53e8e60819f7d5647',
        '0c4c4b75550e75b88735a2e2fe040ea5d3f9d9e11dc249b80a6aff5111735e4c', (
            (1, b'[FRAME] 3 3', b'[FRAME] 2 2'),
        )),
    'monster/newmonsters/spider/slotor1/action/sit.act': (
        'c0d5faf21a5e5b726c958c88c8a8598bcd958658af2b62739cfb81d616e34416',
        'd7315a1e308555d5b5d68b05b4512c4a51ac62f4ca4036e75fc33ec0d435fd27', (
            (1, b'[FRAME] 1 1', b'[FRAME] 0 0'),
        )),
    'passiveobject/actionobject/monster/event_goblin/action/event_bignentan.act': (
        'e779f5849702a3b2aee4367f40eea04838e7948e5d64105ab0f7b18d58c69602',
        '78b26e5babad50fadb92d8a6ebbb17980bda2b650211c28bf1cbe349c836bd14', (
            (1, b'[FRAME] 12 12', b'[FRAME] 9 9'),
        )),
    'passiveobject/actionobject/monster/event_goblin/action/event_bignentan2.act': (
        'ca90563456818790a90ffcb7d735b1298d2b1d745ced14ab80ad40f0d476595b',
        '1a6b7de8527da0fec3246fb0a37493d5fe975acc87df32043e7df1ba0cb0968f', (
            (1, b'[FRAME] 12 12', b'[FRAME] 9 9'),
        )),
    # Keep voice and sound cues on frames that exist. The run loop already has two footsteps.
    'monster/newmonsters/aradwoman/grim_aradwoma/action/damage1.act': (
        '8118e3283f26114476f8dd7be70bda92d047a32cbf14e00c2d3ae901d9a3df90',
        '919bff4ce5d38e1ebf185d9ac7fc5f5c43a3b53c5bab921174a4695eb9d028a3', (
            (1, b'<7::speech_on_Grim_AradWoman_3> 1', b'<7::speech_on_Grim_AradWoman_3> 0'),
        )),
    'monster/newmonsters/aradwoman/grim_aradwoma/action/damage2.act': (
        '5528bd131140fdb63658e2848f787708f5e4c78a01059f16935189d7044fc9db',
        '6ff1d6d8024ad2f6169f7d41d381a9f484116d6945726961089b3ed4aee66ad3', (
            (1, b'<7::speech_on_Grim_AradWoman_3> 1', b'<7::speech_on_Grim_AradWoman_3> 0'),
        )),
    'monster/newmonsters/cartel/normalsoldier/action/reload.act': (
        '922b1327b41af0733f74f3a18a9e04b7801b29037db13108ac9f5e040fc7433c',
        '3c0a4b1455184c6789100e3206fdc6c3603d7ef8987f680ed0de45c0da77fb86', (
            (1, b'`SUBWEAPON_RELOAD` 2', b'`SUBWEAPON_RELOAD` 1'),
        )),
    'monster/newmonsters/goblinkingdom/glig/glig/action/eat.act': (
        '48292d2fdb651956f0c463a77d26620f5122192263c3e29e045eae892e67edf3',
        '105ad8b6049df6a2c995d981105748ea07ef576ef372d60062a3a60017589f9f', (
            (1, b'<7::An090512_17> 9', b'<7::An090512_17> 7'),
        )),
    'monster/newmonsters/lizardman/kungfulizard/action/combo1_finish.act': (
        '97477942b75f41075582303e4ef2da7965368d77140c0a0839b2c4ae3b4784af',
        'a6a603d8c0935ed8dbf8d9cc8158bb5953dae02edd4b5c71a2b9c32b3aefc300', (
            (1, b'<7::kaio_1> 1', b'<7::kaio_1> 0'),
            (1, b'<7::kaio_2> 1', b'<7::kaio_2> 0'),
            (1, b'<7::kaio_3> 1', b'<7::kaio_3> 0'),
        )),
    'monster/newmonsters/ranjerus/gashengrigun/action/run.act': (
        'a0c8e66f91b7d4ab0bc4c439247a798f060ef014e110b63f6a89eec5de65d2ad',
        '2356d90a3bf250118be6635ebf64592733f43cfa368a9d54fd21b4a68f82684e', (
            (1, b'`MINSTALL_01` 6', b''),
            (1, b'`MINSTALL_01` 8', b''),
            (1, b'`MINSTALL_01` 11', b''),
            (1, b'`MINSTALL_01` 15', b''),
        )),
    # Keep down and bounce phases inside the matching down clip, including compatibility actors.
    'monster/newmonsters/bloodmoon/zetes/zetes.mob': (
        'c03ceb161389d0b4c5eaed02d6274c5241e19c80abf845826c3b1567815ef1fa',
        'ce836abffb62b1327ed7e17372908cd893f5ae19b6833307912818f226cfa521', (
            (1, b'[lie frame] 1 2 2 3 5', b'[lie frame] 1 2 2 3 4'),
        )),
    'monster/newmonsters/draconian/magneus/magneus.mob': (
        'e697cb160f5575830d4af6d7f3760bf761f0304b5dcffe6449e19528013562f2',
        '051c8f502376a7ac7ad21ff7ac0cfd6cd7915acaedc4716bb7bb81953cf9a348', (
            (1, b'[lie frame] 1 2 3 4 5', b'[lie frame] 1 2 3 4 4'),
        )),
    'monster/newmonsters/draconian/magneus/magneus_sub.mob': (
        '18f356a94cf494ed22f8a3875cea7c04c7663d7c6e6edf6b4c0c66d9e1ad027c',
        '44320d29093a1c16877ec4a6d066ea282f732abba96226888a617ef637110287', (
            (1, b'[lie frame] 1 2 3 4 5', b'[lie frame] 1 2 3 4 4'),
        )),
    'monster/newmonsters/gbl/webcannon/webcannon.a12legacy.mob': (
        '5935b6f8bb21c6057c72f48a7081477b460328f999ef43212807f87cb495bff3',
        '42919c8c0c91135453539d2592b2349d1d619d9adf3f2de9a23e92a142f30eea', (
            (1, b'[lie frame] 1 2 1 2 3', b'[lie frame] 0 0 0 0 0'),
        )),
    'monster/newmonsters/gbl/webcannon/webcannon.mob': (
        '447284633530e4109e9573b52fcbda9d4ead30a3200778b8f24708ff3acbb6ac',
        '8ce816f7c3eebe151882477341d3fea421bb748f17261b15b47ee3bc709565a1', (
            (1, b'[lie frame] 1 2 1 2 3', b'[lie frame] 0 0 0 0 0'),
        )),
    'monster/newmonsters/goblinkingdom/golgoserver/golgoserver.mob': (
        'd7ea0ec74a338cd052c1ef9b243b07da7f75bf251a7b595d9cd2a138fd7781e7',
        '2be8259b45c477b1c17e8b1a64dcba4201b59a64fcbf14356a8b30879df10fa1', (
            (1, b'[lie frame] 1 2 3 4 5', b'[lie frame] 1 2 3 4 4'),
        )),
    'monster/newmonsters/golem/icegolem/icegolem.a12legacy.mob': (
        '23fa23d722991f4b5a62b47e6de1f01050d0d68445b1e6d420186928bfe4d75c',
        '3b2774032c743b51db2b57941285c9c270041cb3ed3b7dc7fcb1877f4804e9bb', (
            (1, b'[lie frame] 2 3 2 3 4', b'[lie frame] 2 3 2 3 3'),
        )),
    'monster/newmonsters/golem/icegolem/icegolem.mob': (
        '9865b6e96875b42960620cdb80992e686e01984e343474f127d47f4230ff2809',
        'f51af4fa14f807bf1a9f485296b9cbb979447842c8e255105f7cd0186af925a6', (
            (1, b'[lie frame] 2 3 2 3 4', b'[lie frame] 2 3 2 3 3'),
        )),
    'monster/newmonsters/lizardman/lizardman_guard/lizardman_guard.mob': (
        '05007d93b581c8fd036adccbbf152cae79880b62b052745a5b25a394a3c79525',
        'ac173e0da28bf2059a49b6240bf4ab35d3926c36fbebabe47185ef011d1a9aea', (
            (1, b'[lie frame] 2 3 2 3 4', b'[lie frame] 2 3 2 3 3'),
        )),
    'monster/newmonsters/lizardman/lizardman_guard/lizardman_guard01.mob': (
        '3569ee1f802c59d82709371faf6a85659699526cb5a1d8a016606f79b06533b5',
        'f56790a725f4159ea82c26b3a3ab3216ad1c22886cf53dc9b14106a6b081a962', (
            (1, b'[lie frame] 2 3 2 3 4', b'[lie frame] 2 3 2 3 3'),
        )),
    'monster/newmonsters/lizardman/lizardman_guard/lizardman_guard02.mob': (
        '6686e63cb26ee40f14263df82c5ba36de89996f3a8417b8488ba9db22cc43913',
        '9dc8cf36ec7987072ee2250046655fa922b917a6cb49059dea5774e08df7959d', (
            (1, b'[lie frame] 2 3 2 3 4', b'[lie frame] 2 3 2 3 3'),
        )),
    'monster/newmonsters/lizardman/lizardman_guard/lizardman_guard03.mob': (
        '3930fe73419a52e8c0d8313cc659c9ca2a3a745422b9b229f324a6c3f9409033',
        '64ccbad099194a7ac2b55aea4fe33e3094e9cb1874e1a02e462a3d55aef91a6a', (
            (1, b'[lie frame] 2 3 2 3 4', b'[lie frame] 2 3 2 3 3'),
        )),
    'monster/newmonsters/lizardman/lizardman_guard/lizardman_guard04.mob': (
        '04f2a210cdc016748abd66cdfd60690537530e5106fd661cbb3eb3fde94e0007',
        'db0049dec267d4a0911288570520e9c9c7f7c23dec69d51f20c64cc7fd40f529', (
            (1, b'[lie frame] 2 3 2 3 4', b'[lie frame] 2 3 2 3 3'),
        )),
    'monster/newmonsters/lizardman/lizardman_guard/lizardman_guard05.mob': (
        'd6f1a330aa81281c439811f7175faebb8762c9e73ac9e14be3bef442e6e6ad11',
        '277d840f3357bd1663166b5ae97ab17c5a4095437864acd7d05c3e942add6ff9', (
            (1, b'[lie frame] 2 3 2 3 4', b'[lie frame] 2 3 2 3 3'),
        )),
    'monster/newmonsters/ranjerus/jeff/jeff.mob': (
        '9b44d0801361d193f0fcf81e6ead653c9737cb9e5b6f276c05a863ef18e79d35',
        'a29be47fbaa8211c74a8a02180fac2314f54e5e8810824b5f671b95a96b25368', (
            (1, b'[lie frame] 1 2 3 4 5', b'[lie frame] 1 2 3 4 4'),
        )),
    'monster/newmonsters/screamingcave/babynugol/babynugol.mob': (
        '9b8dd5669866fde44220c9785b8b55a39072feb3c85492b8507e2fbd28247c8b',
        'f64b43fe206fbb120c3be4aa893aebe486de216e5187f5d551c7ba411b2c5e06', (
            (1, b'[lie frame] 2 3 2 3 4', b'[lie frame] 0 0 0 0 0'),
        )),
    'monster/newmonsters/screamingcave/babynugol/babynugol2.mob': (
        '0c1b3a542d2177fec4e18fce5166406dd3972f37ecf7186302e8bc66fae6a5ef',
        '42eca62954c2fc932094fa5c318e14c4f5e73401e269b01c7bf5473fde3e9572', (
            (1, b'[lie frame] 2 3 2 3 4', b'[lie frame] 0 0 0 0 0'),
        )),
    'monster/newmonsters/screamingcave/bloodystormhardy/bloodystormhardy.mob': (
        '3ab6d01bf2cb3413a842b49e300a4c76f7f589c1ad636a70e305d1f4b434e233',
        '2f3cf0946152fe7838feefa6ecb0f40e352087118bb07a1acb0769efeb71151e', (
            (1, b'[lie frame] 2 3 2 3 4', b'[lie frame] 2 3 2 3 3'),
        )),
    'monster/newmonsters/screamingcave/eviledge/eviledge.mob': (
        'c3b18e9baca998d64ffa337bdbdb9aaeb9cd0727c3449658da1baece6f251f0f',
        '25a8e2076d4b52f6367a7d860ff5f2a51fbbbb8826be72893adb4f528f566ae1', (
            (1, b'[lie frame] 2 3 2 3 4', b'[lie frame] 2 3 2 3 3'),
        )),
    'monster/newmonsters/screamingcave/eviledge1/eviledge1.mob': (
        '3e3e61278966319b2e5dc89921e574db197673fff6cfb91340bfc0b8f17050a4',
        '7c559993747b5ff40366b743b2f7e3541bfefec895c4f8ba88f29f2d34ae0fd3', (
            (1, b'[lie frame] 2 3 2 3 4', b'[lie frame] 2 3 2 3 3'),
        )),
    'monster/newmonsters/screamingcave/eviledge2/eviledge2.mob': (
        '7e8a49d47e942c554d67861bc2ce245649990b1ea2748ea56262d1feed4bca60',
        '140356c9a496d3dd56855148ef46d85f4f731fb3ad18498c536bb4ead75d9168', (
            (1, b'[lie frame] 2 3 2 3 4', b'[lie frame] 2 3 2 3 3'),
        )),
    'monster/newmonsters/screamingcave/graverobberking/graverobberking.mob': (
        'a513a1f7076d73440a5a00edec2a833790de50d66890836e01f37f33f7ee9dc5',
        'dbef41f7c46af7db13366bce30fdba2c1e1d6e9b7a5adc233dfe98867a8db18f', (
            (1, b'[lie frame] 2 3 2 3 4', b'[lie frame] 2 2 2 2 2'),
        )),
    'monster/newmonsters/screamingcave/skullkane/skullkane.mob': (
        '9190bddf8d8fa1e8028949b8b8bf68710eae38b0de35f94185607d9d4cb4bb90',
        '466600628044ff84a7822611e0bca5cbfa2dfa23b3ba3e89f5dc7e66b2ea8bb1', (
            (1, b'[lie frame] 2 3 2 3 4', b'[lie frame] 2 3 2 3 3'),
        )),
    'monster/newmonsters/spider/slotor/slotor.a12legacy.mob': (
        'bc192215bb64fc3593794415d7194479674d4d489c6fe71d0f15635515cdc834',
        '72180e7092387cdb297e1b249059c0316b36ff7e40c3622bd5947cd3211764f2', (
            (1, b'[lie frame] 2 2 3 2 4', b'[lie frame] 0 1 0 1 2'),
        )),
    'monster/newmonsters/spider/slotor1/slotor1.a12legacy.mob': (
        'fcaaad0e1619203e93141823dc13c22460c524a5468abdad87acc3b318c5a3dc',
        '7ca74cef3150bb51547750a2d270a9aedf78d0b8f487acc463dd2b09c5cbad8e', (
            (1, b'[lie frame] 2 2 3 2 4', b'[lie frame] 0 1 0 1 2'),
        )),
    'monster/newmonsters/spider/slotorblind/slotorblind.a12legacy.mob': (
        'd93004f3e068dc8ffccf98e9a1064a0a3a80f7e16d1a3001211bd0b8d0350c02',
        'a4e148f23761fba792a55dd41a3bf235a794c7b9237b98de0a16129ee8cf9cd5', (
            (1, b'[lie frame] 2 2 3 2 4', b'[lie frame] 0 1 0 1 2'),
        )),
    'monster/newmonsters/thief/grim_marcenary/grim_marcenary.a12legacy.mob': (
        'dfbd08a131aaa4488ff2c1e13ffa6d32441eb174a4a1f00d51de330c85d25d87',
        'ebfeb2734f6ccf10aea6551332a231ea62c60aed7387139d531ba7e443fc5e6f', (
            (1, b'[lie frame] 2 2 2 3 4', b'[lie frame] 2 2 2 2 2'),
        )),
    'monster/newmonsters/thief/grim_marcenary/grim_marcenary.mob': (
        '81c772c2442035692673d0a1e039834557e38424d4124e1448db5c374f733d52',
        '8f44af897c521d28af0e382a6c0414e1be631db9536e00ff295d26ba0f0f07ee', (
            (1, b'[lie frame] 2 2 2 3 4', b'[lie frame] 2 2 2 2 2'),
        )),
    'monster/newmonsters/thief/grim_marcenary_n/grim_marcenary_n.a12legacy.mob': (
        'bfe11970c91f85539206a9cfe67675df3568eb2f6d8ef6f330a5ff1579b99539',
        'a9437ef575b7d55a6dc93e1e205c16ac9dd83ee9d70b75a5ff1685baf4fc9523', (
            (1, b'[lie frame] 2 2 2 3 4', b'[lie frame] 2 2 2 2 2'),
        )),
    'monster/newmonsters/thief/grim_marcenary_n/grim_marcenary_n.mob': (
        '9bc6ce7d49e6aaf52d0807a0648c606e5c0004ccbbf87a06248c167f71b7044e',
        '3e0cfe8be58918bc6d0b9cb622ac75218ad4d42282136d3ea748344231966782', (
            (1, b'[lie frame] 2 2 2 3 4', b'[lie frame] 2 2 2 2 2'),
        )),
    # Bound the alternate branch of the tree throw, and supply the missing howl cooldown.
    'monster/newmonsters/cartel/westcoast/tree_thrower/tree_thrower.mob': (
        '1e2c517ccfb2f3074ccc66d6e7c5f6656c6e1dbee962c20ee8dc78b1e9025e5c',
        '68d1d5fc64d21e719aa4fa1068977fdf698adc279c948ff555f664980e09f653', (
            (1, b'`Action/shootTreeCenter.act`',
             b'`Action/shootTreeCenter.act`\r\n`Action/shootTreeCenter.act`'),
        )),
    'monster/newmonsters/snowman/frenken/frenken.mob': (
        '40a575cc4519e308f9f5d60e0f1359270cb59a1cd34a042d2d898fa49485d955',
        'a8151a3b25930a1f29af5b249fe48d64139a738bd84d648197d9b5c577446ea7', (
            (1, b'[/cooltime]', b'20000\r\n[/cooltime]'),
        )),
    # Canonical height tests and ordered min / max endpoints for randomized movement.
    'monster/newmonsters/aganzo/sinead/action/beforeattackfake.act': (
        'a72b0ba593311d1c6ebce6259095bf3b917208d4afa815c13a2a0a4106baaedd',
        'e1c6497f02ad29555e04f73a235073fbb66efe933aa16e1536c9ab47341fa7bc', (
            (2, b'[RANDOM] 100 -100', b'[RANDOM] -100 100'),
            (2, b'[RANDOM] 150 -150', b'[RANDOM] -150 150'),
        )),
    'monster/newmonsters/aganzo/sinead/action/fake.act': (
        'ba2e3b763891624162cfd93a1115110e3862d9de981be8bfc76d2fea24751246',
        '11031486e485568b0f9a3a48db52f393e490a6f9b35b904fa7ae26a3384e018b', (
            (2, b'[RANDOM] 100 -100', b'[RANDOM] -100 100'),
            (2, b'[RANDOM] 150 -150', b'[RANDOM] -150 150'),
        )),
    'monster/newmonsters/aganzo/sinead/action/runaway.act': (
        '9ac92ac8f5e40f764cd2c6a95d56cea4d4345194278e9352a93252bcf26d793d',
        'ddc411d61a657b8169912d65638cfda8713d9e64186ee4db5e16cc8f2de5ea7b', (
            (1, b'[RANDOM] 100 -100', b'[RANDOM] -100 100'),
            (1, b'[RANDOM] 150 -150', b'[RANDOM] -150 150'),
        )),
    'monster/newmonsters/bantu/_buffalomalaga/action/fastjump.act': (
        '70361afa79d320020be2ee915a6944102717d20ba6bdc411799039216d6a61ba',
        '29fadba33f869231ecbced26d85671f2be3d451f228474f785f345be075dbf4b', (
            (1, b'[ZPOS] [=<]', b'[ZPOS] [<=]'),
        )),
    'monster/newmonsters/bantu/_buffalomalaga/action/fastjump1.act': (
        'ce8b5cb1d46dedf36b1bb96908ab13f5a4f1b007dee9c01f1e95ce773cdec2f3',
        'ecf9b8e4f86a504740881d4c54596c3f3ce62d67321ce948ff3a1ceefa99b57a', (
            (1, b'[ZPOS] [=<]', b'[ZPOS] [<=]'),
        )),
    'monster/newmonsters/bantu/_buffalomalaga/action/fastjump2.act': (
        '93b6a2283d14c4c4463f8a8702b7af4348f136a48814dde281dc3536cb7574ad',
        '7c1b951914711e09194f6a49b5b0a8d7121d12df4c17822b184494b7c4c26ea6', (
            (1, b'[ZPOS] [=<]', b'[ZPOS] [<=]'),
        )),
    'monster/newmonsters/bantu/_buffalomalaga/action/jump.act': (
        '4c259522fa5f5bc2b96b3aa5ece84be5b55321313cd142d7b5b3e4d2f9cfe48a',
        'cf10f34266a17d6e1f71515eae7952887bd36b86460da7e748a2b25005c7a8c0', (
            (1, b'[ZPOS] [=<]', b'[ZPOS] [<=]'),
        )),
    'monster/newmonsters/bantu/_buffalorari/action/chainrariat6.act': (
        '6028459c24059647c137ac269caa06d5764a2ad3077d39de7ec45ce2ec956a43',
        '06e26427b035c1d37a7355a1333d5695fa3b28173c3054eb692049d93e555251', (
            (2, b'[RANDOM] 50 -50', b'[RANDOM] -50 50'),
        )),
    'monster/newmonsters/bantu/_buffalorari/action/greatrariat.act': (
        '1711c183ad1285bd2e9cf4b6c999fe0704b6091e00c16dd24e590fc3b07fe67a',
        '143fba412a7c612737c69eafe77b36fa2bbed8f9c88eaf4b5c73feb5ef04d00b', (
            (1, b'[RANDOM] 200 -200', b'[RANDOM] -200 200'),
            (1, b'[RANDOM] 300 -300', b'[RANDOM] -300 300'),
        )),
    'monster/newmonsters/blood_an/goblin_propeller/action/damagemove.act': (
        'ce635b9bec9095396c469f3e0c9bf79520f21c4aef5e3322b8f4af93697b577f',
        'afeb12270606b2831d38ca894b902be6e80130fa40bc01f50074516ab9d327be', (
            (1, b'[ZPOS] [=<]', b'[ZPOS] [<=]'),
        )),
    'monster/newmonsters/cartel/westcoast/bunkertank/action/damage1.act': (
        '046a61feabb9dfa35853341f3d47c08dc0de26ec325cddff3c37c16fd94d6805',
        'e0bf0d10396afb4c86a71ca8ac2cb3457bc49c6d8bc19ba6f39161dd1a7f255a', (
            (1, b'[RANDOM] -20 -50', b'[RANDOM] -50 -20'),
        )),
    'monster/newmonsters/flydragon/serimalion/action/dash.act': (
        '10b3fcbaf5a307467621fe4efe7b6be31a2554c936f22bee25aee74635b90c5f',
        '37c264051859360951ec783f00a47f6a8a6f206ead4131fe39679b3749f23c22', (
            (1, b'[ZPOS] [=<]', b'[ZPOS] [<=]'),
        )),
    'monster/newmonsters/gbl/hydracle/action/rolling.act': (
        '1bf9e424270728a5a8cda9160d74875d02127dca04baefd41e40fc62ac9dd043',
        'a274d0312f77f02656db586ecc2b5986a2ae5ffb581e4bc6e157491b221e89d9', (
            (2, b'[ZPOS] [=<]', b'[ZPOS] [<=]'),
            (1, b'[SET ACTION] [CUSTOM] 1 [NOW]\r\n[/BEHAVIOR]',
             b'[SET ACTION] [CUSTOM] 1 [NOW]\r\n'
             b'[/BEHAVIOR]\r\n'
             b'[TRIGGER]\r\n'
             b'[LIMIT] 1\r\n'
             b'[IF] `time` [+] 6500 [<=] [GET TIME] [/IF]\r\n'
             b'[DO BEHAVIOR] [ME] 4\r\n'
             b'[DO BEHAVIOR] [ME] 6\r\n'
             b'[/TRIGGER]\r\n'
             b'[BEHAVIOR]\r\n'
             b'[SET SPEED]\r\n'
             b'[Z AXIS] -1200\r\n'
             b'[/SET SPEED]\r\n'
             b'[/BEHAVIOR]\r\n'
             b'[TRIGGER]\r\n'
             b'[LIMIT] 1\r\n'
             b'[IF] `time` [+] 8500 [<=] [GET TIME] [/IF]\r\n'
             b'[DO BEHAVIOR] [ME] 5\r\n'
             b'[/TRIGGER]'),
        )),
    'monster/newmonsters/gbl/vangelis/action/attack3.act': (
        '1b04f40e310f0f94189a7eec237736d68538775710b3c114cff3c6ceb01b7a06',
        'f718ec6a18f2ace6f6eacaa6b749c16f22ca2a5b56ba6ae7d3b6f852c9503de3', (
            (3, b'[RANDOM] 50 -50', b'[RANDOM] -50 50'),
        )),
    'monster/newmonsters/goblinkingdom/golgo/action/nochair_rollingjump.act': (
        'f5442f5b877315b7c0e61cf48894fc1024a0b603d5c9198756cdbef092c9e89d',
        '356b8faf6b80fbcfc6ccb155c401efca5949acce6fda4392f79bcd3292db63e2', (
            (1, b'[RANDOM] 80 -80', b'[RANDOM] -80 80'),
            (1, b'[FRAME] 2 2', b'[LIMIT] 40\r\n[FRAME] 2 2'),
        )),
    'monster/newmonsters/heaven/mechanicgiselle/mechanicgiselle/action/timeattack.act': (
        '21a34c3681aae5d68986cca5ec490cff378f503821315daa4b433d04763e9c20',
        '14e1f833c9e1f6bf9ae80aa410a5f602fe9d6ed7dab8178a3c91d55bc53da9fb', (
            (3, b'[RANDOM] 200 -200', b'[RANDOM] -200 200'),
            (3, b'[RANDOM] 500 -500', b'[RANDOM] -500 500'),
        )),
    'monster/newmonsters/lizardman/kungfulizard/action/counter4_1.act': (
        'eefa457504294fc38e2c868bf88114332d5fb5705f78eafd8907523ca07697db',
        '5cf86a7cf2e214b4ab92e7a203edf6ddb55139a9b5f4649c890e7ac9605b2003', (
            (1, b'[ZPOS] [=<]', b'[ZPOS] [<=]'),
        )),
    'monster/newmonsters/lizardman/kungfulizard/action/down.act': (
        'ca5a91911f0378038e0f9690926b4160ef23abfa58a071dd55bfba9f1e5ef0d3',
        'a3365e24685b46556a44b578063975c4f1d7848d5278772bf11bf5742eac0771', (
            (1, b'[ZPOS] [=<]', b'[ZPOS] [<=]'),
        )),
    'monster/newmonsters/ranjerus/jeff/action/rolling.act': (
        'e091882a62a67bb788e7a7b9fd191526ad1bda7b7dc373e4e952948f17847c11',
        '78ddbfb128ccede78ac4962c676af78b898ce125aaa28c15aafb64ca23c1ff7a', (
            (1, b'[ZPOS] [=>]', b'[ZPOS] [>=]'),
        )),
    'monster/newmonsters/screamingcave/eviledge/action/cast.act': (
        '53b4f722c728d97cc11df284222c63595843598748f1cd2c50c5afdcba987523',
        'b56fafe0a3be7d544cdd714ca5f6d8b598785c48f5d1bbcbdc03d878aa7d38bc', (
            (1, b'[ZPOS] [=<]', b'[ZPOS] [<=]'),
        )),
    'monster/newmonsters/screamingcave/eviledge1/action/cast.act': (
        '53b4f722c728d97cc11df284222c63595843598748f1cd2c50c5afdcba987523',
        'b56fafe0a3be7d544cdd714ca5f6d8b598785c48f5d1bbcbdc03d878aa7d38bc', (
            (1, b'[ZPOS] [=<]', b'[ZPOS] [<=]'),
        )),
    'monster/newmonsters/screamingcave/eviledge1/action/cast2.act': (
        '47ddb1405c0718be717f0407dde8c84e2334cc4cb619c19da4ec8e2028aa57a3',
        '0ee8650770859cd664ae781a041b65924f8d25d80c2ad25c888b3587c7eaee85', (
            (1, b'[ZPOS] [=<]', b'[ZPOS] [<=]'),
            (1, b'[/IS INDEX]', b'[/IS INDEX]\r\n[/CHECKUP]'),
        )),
    'monster/newmonsters/screamingcave/eviledge2/action/cast2.act': (
        'ed2aef32bca7b8dda89689dbd6635ea2145b6ee3c98bd40ae515a7f56e9d8278',
        'da3ea05113506523ec4d4145e7c78266edef8d2f37b532d150642978864f1a9f', (
            (1, b'[ZPOS] [=<]', b'[ZPOS] [<=]'),
            (1, b'[/IS INDEX]', b'[/IS INDEX]\r\n[/CHECKUP]'),
        )),
    'monster/newmonsters/spider/slotor1/action/webattack.act': (
        '8554df565b9eeed93f0c18ecac241500f082cfe19d634197a93bafb7d3b218bf',
        '60d2600f7ff730a6571ebc2d5afcdd4214d151ac58bb770f0dce5d2c854b6998', (
            (1, b'[ZPOS] [=<]', b'[ZPOS] [<=]'),
        )),
    'passiveobject/actionobject/common/oli/action/burnttree0.act': (
        '4e12aaed89d84c00a0d0443d38161e2d2842083ea8c13b48d54c5e200d8f3797',
        'e0fd6774f480dc94940000c8cc5cbf1017f13bbc29fa08bb476b09e045bb2c79', (
            (1, b'[ZPOS] [=<]', b'[ZPOS] [<=]'),
        )),
    'passiveobject/actionobject/common/oli/action/monstertrapdrop.act': (
        '76b857f99562a02e43e5dec326b91551369ca71f6795478cce15f869387e34b8',
        'ce189658442d9e2a76fb995f3a3f661e45d61c2972702d6038a39838eafd41d5', (
            (1, b'[ZPOS] [=<]', b'[ZPOS] [<=]'),
        )),
    'passiveobject/actionobject/monster/action/hydracletentacle.act': (
        '066249aaab6e8206f5f6841954b5bfd52e5eba89e7af88e5ee526945550f6f35',
        '8aed11869f679cf0eaa12ce60a46b6e4cf6956ed7b32096db54cae0aa2548494', (
            (1, b'[ZPOS] [=<]', b'[ZPOS] [<=]'),
        )),
    'passiveobject/actionobject/monster/action/rocketman_rocket1.act': (
        '42a61bd9931b353b7786bbbfdba9b466d98a99f03ace1197358f367f8e2800a8',
        '8699ac62cb3163c93f117fa70d31220ce900507f448e36591f24c186e3d53ea0', (
            (1, b'[ZPOS] [=>]', b'[ZPOS] [>=]'),
            (1, b'[RANDOM] 150 -50', b'[RANDOM] -50 150'),
            (1, b'[RANDOM] 70 -70', b'[RANDOM] -70 70'),
        )),
    'passiveobject/actionobject/monster/giselle/action/newmissile2.act': (
        'e958bd886b880ecbeb44763a5d9c90488900cace6cf3287f095ae412c86fbb31',
        '57a083450bea8dcedacf5a7a48a61e40d93ab41b6c880862dc33acbe000a570f', (
            (1, b'[RANDOM] -20 -40', b'[RANDOM] -40 -20'),
        )),
    'passiveobject/actionobject/monster/jeff/action/jeff_obliquemissile.act': (
        '628fa4daafccda7d3762301134e8355373f1707aedc4bb1661952b5a9caa63d1',
        '0b898139d3621b8fec28b075631a199303ae854fc9afd8d77f4660550b0a2add', (
            (1, b'[ZPOS] [=>]', b'[ZPOS] [>=]'),
        )),
    'passiveobject/actionobject/monster/jeff/action/jeff_stingermissile.act': (
        '716c2d44d8c0b56d89b64c388060300131a259828a3508c48f9857cf6a95e491',
        '4ff0e5350f95c252ec2edd44228495faf196daf27e80e3c8d3f6f994c4808a00', (
            (1, b'[RANDOM] 200 -50', b'[RANDOM] -50 200'),
            (1, b'[RANDOM] 50 -50', b'[RANDOM] -50 50'),
        )),
    'passiveobject/actionobject/monster/jeff/action/jeff_stingermissile2.act': (
        'e1a7f0d2f83bd99bd0652ae2bb9499dd52712e7b2afa2c53acfde0f0526b9a4b',
        '91ee392fba75386bd1a32ff03ce66b5c98f43fb70d018970dbef1e6eb270c5e4', (
            (1, b'[RANDOM] 50 -50', b'[RANDOM] -50 50'),
        )),
    'passiveobject/actionobject/monster/roket/action/ranjerus_rocket1.act': (
        '6afcc51fcc231ac36c9b5225b2ac5ab46bf04af385c9b92f0382775cae121322',
        '44b56af21cb9b09aa8a31095c0a6d3922a2c88ff20c73dc94a63c18e94fb10f0', (
            (1, b'[ZPOS] [=>]', b'[ZPOS] [>=]'),
            (1, b'[RANDOM] 150 -50', b'[RANDOM] -50 150'),
            (1, b'[RANDOM] 70 -70', b'[RANDOM] -70 70'),
        )),
    # Bound only airborne frame rewinds. Let the existing recovery frames finish the action.
    'monster/newmonsters/direzie/action/drill.act': (
        '89666d14a5f89e34ec38273016d94011ec7705192a7ad54c7d0f78a7da43de03',
        'a4a1b5fa6d739b9d09429ec5b61a917be95d0e5e63315201e79511ecf70d85a2', (
            (1, b'[FRAME] 6 6', b'[LIMIT] 16\r\n[FRAME] 6 6'),
        )),
    'monster/newmonsters/direzie/action/jumpdrill.act': (
        '64c65ee98d6137188fb14c7a251ee22318d6861df65ac6d1fff1827e51b1086a',
        '1958ece4ca9ba1a18467ec595ef505ddd0e220f7af3a49f83f02d4bbba47e068', (
            (1, b'[FRAME] 4 4', b'[LIMIT] 16\r\n[FRAME] 4 4'),
        )),
    # Close object filters before dispatch, including door switches, phase transitions and summon cleanup.
    'monster/newmonsters/bantu/_rabbitmedusa/action/damage1.act': (
        '0a6a4a6765f27d2d27c5981e3120494b7ca2e75163c42fee3f20c2e50b842425',
        '2dad1c64d25b13f5fca222f5d085fee596bc9ce5d0692c959cd6f385a1f067bf', (
            (1, b'[/INDEX]', b'[/IS INDEX]'),
        )),
    'monster/newmonsters/bantu/_rabbitmedusa/action/nomotionorderattack.act': (
        '13269a7a730e0d4a5a7ad8ce8ac5f48a6a6144b2847be3cb20e63ffc2e338cc7',
        '01a422e8b9d181ad5a34c79ec063dc59498b703a54bcd35f015dc6d78f81dbe0', (
            (1, b'[/INDEX]', b'[/IS INDEX]'),
        )),
    'monster/newmonsters/bantu/_rabbitmedusa/action/orderattack.act': (
        '4b07971abcfaebff7509ca888f624f18fce72b3e3b666a6a6e4b9eb09146f4c3',
        '76ace1e03d28f81e786ad2ef7c77b9ea10d180eaccf3fb613b43d11d5d3830a1', (
            (1, b'[/INDEX]', b'[/IS INDEX]'),
        )),
    'monster/newmonsters/bantu/_rabbitmedusa/action/ordercover.act': (
        'c374f6037652a345441e793793c31a9af18bb65567179288688088e272865edc',
        'de3706d54ab134d8384104668df31cde25c54b57ea5507742de94c20453f17ca', (
            (1, b'[/INDEX]', b'[/IS INDEX]'),
        )),
    'monster/newmonsters/bwanga/action/jumpandcrash.act': (
        '5f330d9a3f4ca99d677357dab08b2165f4072475eab7a9046f51b8dbfd2d50db',
        '3c3777d8bd7971831ceb8759af9e09c87842adc073285e8ca9ea1db4570f2387', (
            (1, b'[/IS OBJECT TYPE]', b'[/IS OBJECT TYPE]\r\n[/CHECKUP]'),
        )),
    'monster/newmonsters/cartel/cypher/cypherobject/action/stay.act': (
        '2415e3888dfd0f9caa038bdb57f76a15d3bc190138ff0100fdbf7db590dac62c',
        'c15d08b274476e711bf8b45f6a86c18d32aea8c5c042ad58027de48e4473b260', (
            (1, b'[/INDEX]', b'[/IS INDEX]'),
        )),
    'monster/newmonsters/cartel/cypher/cypherobject/action/wait.act': (
        'c0806e547ecd33286f3431b393d7f94f6c50c3703a07f6db8300df397078c2db',
        '6c0d7cb800c6583364dcb16d94178baa515616155ffa4a6d12590a7dcdfe22e7', (
            (1, b'[/INDEX]', b'[/IS INDEX]'),
        )),
    'monster/newmonsters/cartel/cypher/darkcrow/action/order.act': (
        '0c6ff2bca0fc21b0b0256fbc649b1ee6ff9ad312013cbda3243b03b5cde16872',
        '890d81bc9183f1599468127ba7ff551f119c579f9881d07cf6064df42dee9816', (
            (1, b'[/INDEX]', b'[/IS INDEX]'),
        )),
    'monster/newmonsters/cartel/westcoast/rod_boss/action/order.act': (
        'a887547d701f3dd6260f9c495f31d5f0023b9180c201c6cb2795563e890fd52e',
        '1fd2f3266e068ec08dd417d6aea618cdec87f26cc09c66157a5fe55d491c0827', (
            (2, b'[/INDEX]', b'[/IS INDEX]'),
        )),
    'monster/newmonsters/goblinkingdom/tree/leader/action/order.act': (
        'd40d589ee0e1564c92a016daa229e3b94b2a1e6764fb25a0d9580829a4f3d542',
        '860c2bef8829887da7387cbff38e66572f3c76d1e3ca733a84a7b5997506ed4b', (
            (1, b'[/INDEX]', b'[/IS INDEX]'),
        )),
    'monster/newmonsters/lizardman/basilisk/action/die.act': (
        '588c8057b0fac07d1e6231f065daeedde86db07fb56beae9f35be9044eb15074',
        '10ce462f3e9488edbe4ad9db883f8efed70d62c508f8563bc0df01e4aaedd6f9', (
            (1, b'[IN INDEX]', b'[IS INDEX]'),
        )),
    'monster/newmonsters/lugaru/firelugaru/action/jumpattack1.act': (
        '9c06e3351051f21fd04a63cb7200d1fa02e14d784d4782304961e247a7afb27a',
        '69e536737a2acdc3638061dcf5d7e2b03caa999998f51db697b173bfdee090bb', (
            (1, b'[/IS OBJECT TYPE]', b'[/IS OBJECT TYPE]\r\n[/CHECKUP]'),
        )),
    'monster/newmonsters/lugaru/firelugaru/action/releasebite.act': (
        '1fc7df04436256a211d63294c16f3162b3bb97d4f1bf67d7a86ee8a26f0d8e73',
        '2cc5752681fc5b531cdc84fa3a57921668534dc4ee38054731ee208ced4b42fb', (
            (1, b'[/IS OBJECT TYPE]', b'[/IS OBJECT TYPE]\r\n[/CHECKUP]'),
        )),
    'monster/newmonsters/ranjerus/jeff/action/oder_comeon.act': (
        '58c9afc9021c272c35584cf93a4f5d42567917cccf32f1bf358ef7d8206682c0',
        '9c1e59aa7aaff3cb277162d6eb6eb929b8bacd27fa2fabe0f49a6ee8194ce6eb', (
            (1, b'[/TEAM]', b'[/IS TEAM]'),
        )),
    'monster/newmonsters/ranjerus/jeff/action/oder_shoot.act': (
        '18c2d67f5ba71cf338757c667925732205b449e8010d6779878bd3094163868b',
        'f5bdb9660cf8e21a8abf09af7b223086e1d92cfb9d53889467a7450b51800510', (
            (1, b'[/TEAM]', b'[/IS TEAM]'),
        )),
    'passiveobject/actionobject/monster/action/isadorasun.act': (
        '1e66adf94a04f3f328653e7f5bef44eecb3cba60e8d8583869828319e37c9ece',
        'a18a37a3e6dc5d78562c8da336518255d577621b6389a28a13b6b86fb1ee1ec8', (
            (1, b'[SET SPEED] [Z AXIS] -50\r\n [SET SPEED] [X AXIS] 50',
             b'[SET SPEED]\r\n[Z AXIS] -50\r\n[X AXIS] 50\r\n[/SET SPEED]'),
        )),
    'passiveobject/actionobject/monster/gashengrigun/action/summon.act': (
        'f980e6fe167ed5c11f7ada95e42fb36b081b0ef356384e8017ad50e79d82e5d7',
        '3d61493c7a93da67489c6bd208527dfb7f3636dc2306ebe3cdbc38b5a0898823', (
            (1, b'[/SUMMON MONSETER]', b'[/SUMMON MONSTER]'),
        )),
    'passiveobject/actionobject/monster/grim/priest_noirfera/action/priest_ball1_loop.act': (
        '93202c1d8580f029686d568b257abba2e26fe4b10e9213004bfe3293ae93b559',
        '009faa17f2641ce6034835d3111c9d817f57e9ae58a46dbad9b4e7999c026f4c', (
            (1, b'[DISTANCE] [<=] 50\r\n\t[CHECKUP]', b'[DISTANCE] [<=] 50\r\n\t[/CHECKUP]'),
        )),
    'passiveobject/actionobject/monster/grim/priest_noirfera/action/priest_ball2_loop.act': (
        'bc342c5054900481657bf337fe6ce0f5d67ac469f1583db4a53703f118fb368f',
        '1164843f5434192a1588d0836034e97cba4afded70603452b4983eb2088c1b15', (
            (1, b'[DISTANCE] [<=] 50\r\n\t[CHECKUP]', b'[DISTANCE] [<=] 50\r\n\t[/CHECKUP]'),
        )),
    'passiveobject/actionobject/spc/_cypherobject2/action/stay1.act': (
        'a7a569c3b8b4ac59515412c35f7edcafa18cd34ec03ab454d7e8256168b8c5c0',
        'b14249244fb6aecd4ba6d34db56896a7f521a12a9f14680119dd476ee8bc2073', (
            (1, b'[/INDEX]', b'[/IS INDEX]'),
        )),
    'passiveobject/actionobject/spc/_cypherobject2/action/stay2.act': (
        '5ecb81bae65772405aed9522a7e0ed5d2fcf0d9b67838d8165fd9673033db2d7',
        'b89746af95beaf9365c3268f9fa5d14b7032f4196dddbaf60b680a9b7360e61f', (
            (1, b'[/INDEX]', b'[/IS INDEX]'),
        )),
    'passiveobject/actionobject/spc/_cypherobject2/action/stay3.act': (
        '6676e9273456df4fb41c29f423d941f205d1136c83db1ad84ccb734ecfa997c4',
        '1bcf9882a21321bbbf4f72a6a1d22b65411340d5ad0311701c3dc5cfc8b2a79a', (
            (1, b'[/INDEX]', b'[/IS INDEX]'),
        )),
    'passiveobject/actionobject/spc/_cypherobject2/action/wait.act': (
        '2cb59f657b1af5e803f9f09ad1b029638649ea6cc20bba39ec72f31405561618',
        'c8fb38eb60eacb2d6bfc0b74971ef0eda8d31870f9945bdf5c5a60d0c21bc012', (
            (4, b'[/INDEX]', b'[/IS INDEX]'),
        )),
    'passiveobject/actionobject/spc/_isilientree/action/body.act': (
        'b7a2027363fafc8d37e775440535022a450ee3e2731ab0bd8508b6c59c9d8ed9',
        'b0a35bbbc181f9881075bfe746f011b06e1bde34e3fa2c69b82343240266b593', (
            (1, b'[/INDEX]', b'[/IS INDEX]'),
        )),
    'passiveobject/actionobject/trap/action/eventbarrier.act': (
        '01da9f2e1509ae71da25a05d641278fbe0986ea1aba90bcaba1c895facd7a521',
        'e43b1d662e6e347c9b87d2ec4fe1f83cf9718bf59589fdfeb020b6d0027c95a6', (
            (1, b'[/INDEX]', b'[/IS INDEX]'),
            (1, b'[/TEAM]', b'[/IS TEAM]'),
        )),
    'passiveobject/actionobject/trap/action/goblinbarrier.act': (
        '8b22313692261ae97c610d0128aef76d37995dcf6555426159ae4c6a801aae5b',
        'ef2860fb419f1b1236016b169bcd5619cc6fe07e2c07aabf5f478443dd4af5ec', (
            (2, b'[/INDEX]', b'[/IS INDEX]'),
        )),
    'passiveobject/actionobject/trap/action/queen_switch.act': (
        'bdb278abf2a0164b624190bbae218819322f93dae30aab142f2bef18684fea43',
        '5db2c1fea8833a88d5c1ba9888ab757696768ffd10387cd847b30fa18597f25e', (
            (1, b'[/INDEX]', b'[/IS INDEX]'),
        )),
    # The low-HP replacement move of summoned clown 61437 uses one 12-frame Throw clip.
    'monster/newmonsters/silverspoon/silverclown_crutches/action/a_rara.act': (
        'ad3a975de111b9b4b0aaf7a74b412842938f3253ac2487cc977290902acc6623',
        'f71e9fdfc66f87e5a2b3baea61468b159499c29bb23397875e75bab7122afb52', (
            (1, b'[MOTION]\r\n\t[BASE ANI] `../Animation/Throw.ani`\r\n[/MOTION]\r\n\r\n[MOTION]\r\n\t[BASE ANI] `../Animation/Throw.ani`\r\n[/MOTION]\r\n\r\n',
             b'[MOTION]\r\n\t[BASE ANI] `../Animation/Throw.ani`\r\n[/MOTION]\r\n\r\n'),
            (1, b'[FRAME] 11 11\r\n\t[DO BEHAVIOR] [ME] 0\r\n\t[DO BEHAVIOR] [ME] 1',
             b'[FRAME] 10 10\r\n\t[DO BEHAVIOR] [ME] 1'),
            (1, b'[FRAME] 12 12', b'[FRAME] 11 11\r\n\t[DO BEHAVIOR] [ME] 0'),
        )),
}


def patch_entry(path, original):
    before, after, operations = TARGETS[path]
    if digest(original) != before:
        raise ValueError('Unexpected original entry ' + path)
    data = original
    for expected, needle, replacement in operations:
        if isinstance(needle, bytes):
            count = data.count(needle)
            data = data.replace(needle, replacement)
        else:
            data, count = needle.subn(replacement, data)
        if count != expected:
            raise ValueError('Wrong match count in ' + path)
    result = fit(data, original)
    if digest(result) != after:
        raise ValueError('Unexpected patched entry ' + path)
    return result


def write_archive(pvf, name, destination):
    if name not in (CLIENT, SERVER) or not pvf.classic or digest(pvf.data) != BASE[name]:
        raise ValueError('Expected the corresponding preview.78 archive')
    edits = {}
    for path in TARGETS:
        original = pvf.read(path)
        edits[path] = original, patch_entry(path, original)
    write_legacy_entries(pvf, edits, destination)


def update_pin(library, client_sha):
    return sync_pin(library, client_sha, BASE)


def build_update(files, source, revision, patched):
    return build_overlay(files, source, revision, patched, base=BASE,
                         prior='2.6.0-preview.78', version='2.6.0-preview.79',
                         record_key='encounters20261215', relay=RELAY)
