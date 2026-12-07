# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""60 seeded COCO val2017 images (seed 20261130), Flickr licences 4/5/7 only; per-image sha256 from the Hub."""

from __future__ import annotations

# (file, image_id, licence_id, sha256, size)
# fmt: off
IMAGES: tuple[tuple[str, int, int, str, int], ...] = (
    ("val2017/000000006723.jpg", 6723, 5,
     "1d3ba71e9002721a2bc18791f3c86578d6de38fb61640803657276d53e73663f", 200461),  # pragma: allowlist secret
    ("val2017/000000006818.jpg", 6818, 4,
     "99479f61ef2931ea70e161db0859e8706c6e48f13e8cb0798959f52433b01b98", 77539),  # pragma: allowlist secret
    ("val2017/000000012062.jpg", 12062, 4,
     "319d58f0fa008d076b766671a5b607f94614f6005f773adced54a57567aa28fb", 227134),  # pragma: allowlist secret
    ("val2017/000000019402.jpg", 19402, 4,
     "b08173e02dc865e7f13fecbcbed574b70271c07fef6023236d0dea8d6bf77619", 173626),  # pragma: allowlist secret
    ("val2017/000000064495.jpg", 64495, 4,
     "57c99cd4703a6c54282dde37cb83c05e08619776beb766c3b06f9acdff0357b8", 251532),  # pragma: allowlist secret
    ("val2017/000000064499.jpg", 64499, 4,
     "59e1d75bb19d61b4e6935e1701ca3a4e3abfa4cca546f81a2ca965992f4c9535", 202887),  # pragma: allowlist secret
    ("val2017/000000076416.jpg", 76416, 4,
     "f21eb87831efba38ef9ccea8a5699b222b614fddf716e1486653ce79ffaef463", 241984),  # pragma: allowlist secret
    ("val2017/000000085772.jpg", 85772, 4,
     "c21e2a798c8463fa01aace0312ddfb55bd6898565c8c3f6c22e87ea0d803128d", 155556),  # pragma: allowlist secret
    ("val2017/000000089556.jpg", 89556, 4,
     "b78eb0eb1250b86210658687ff5063428e0cbff2858d4e07d8dee107ae1964f8", 209329),  # pragma: allowlist secret
    ("val2017/000000097278.jpg", 97278, 5,
     "dd79077cea11398cd456ee48f7f1124265881a75eb3459c1f527681d1d859590", 105630),  # pragma: allowlist secret
    ("val2017/000000100274.jpg", 100274, 5,
     "18a930e65771a5c2954229da0b448d2ab74b03a3e6179cae61c212d52f5ff3cd", 209410),  # pragma: allowlist secret
    ("val2017/000000100428.jpg", 100428, 5,
     "b93715083071f1c221b9221191225533062d07fce19814760ec72fb5156106af", 168300),  # pragma: allowlist secret
    ("val2017/000000105335.jpg", 105335, 4,
     "c304cfc54f2b3ee939e1e9cb5a710a42cd8647c1256348c3e24cfd218e8a77a9", 109988),  # pragma: allowlist secret
    ("val2017/000000117719.jpg", 117719, 5,
     "347879f8b17e27bbe503a00f8fe6963c0519f35e4d3db5ecdad92de924024744", 132184),  # pragma: allowlist secret
    ("val2017/000000129113.jpg", 129113, 4,
     "7afcf3b9fe07b838a808faf6cf1ba83e1527ad4e63fa79173f8a339bc3114d0d", 294374),  # pragma: allowlist secret
    ("val2017/000000132329.jpg", 132329, 4,
     "78a2bdb448e5729fe89f9a4c768bdf6164ccb992e52aa7469d3c4c82a8707e49", 70867),  # pragma: allowlist secret
    ("val2017/000000132622.jpg", 132622, 4,
     "839511d6f6e7688d319b01d6977fc2cc642cb91e8fae4a2e0562c1322d894bf2", 180609),  # pragma: allowlist secret
    ("val2017/000000134882.jpg", 134882, 4,
     "d2a42fe606563d125e105246e6cd473f098338364b51f085da8a97d5943876c5", 261857),  # pragma: allowlist secret
    ("val2017/000000147729.jpg", 147729, 4,
     "782dad235c2987b86e846f5578ba997f4388b37d57ebd35e85a1e5e87424c1b4", 131815),  # pragma: allowlist secret
    ("val2017/000000167353.jpg", 167353, 4,
     "8e6737773e7548e3fc299c7dc5e255b5997c0b05e08423f016b277719e8232a0", 153975),  # pragma: allowlist secret
    ("val2017/000000182417.jpg", 182417, 4,
     "688c4a3bf75a7dd19a9401d7f105f9675d50b2b1bc01a1355320878500e4d1fd", 132008),  # pragma: allowlist secret
    ("val2017/000000189775.jpg", 189775, 4,
     "931ab2db3edab06d9790a9a9b947550b005aa7dc42759e4188c6b5fa810d701b", 162649),  # pragma: allowlist secret
    ("val2017/000000191013.jpg", 191013, 5,
     "c630ba727a128d2e4d42c4498bd9b7e50d7564c23905925865186bbb529c37b3", 205929),  # pragma: allowlist secret
    ("val2017/000000220584.jpg", 220584, 4,
     "343e0e3a67454826a63962f938585a73ea42da422d912c8c16978c142496c8e6", 158591),  # pragma: allowlist secret
    ("val2017/000000221502.jpg", 221502, 4,
     "8f684f768d51ee5058fb6cead30953e22a1cf0bb657ad6c53e5facc522e1b3c8", 239880),  # pragma: allowlist secret
    ("val2017/000000229358.jpg", 229358, 4,
     "2c8d100ab71de8b3ef22f3d0999aec2174bf10a911712e1d7bb3de1e2def6eb7", 84297),  # pragma: allowlist secret
    ("val2017/000000232088.jpg", 232088, 4,
     "63400110213661d864e373199072bed07218f942294463c7b613754d9252bb8a", 172623),  # pragma: allowlist secret
    ("val2017/000000240250.jpg", 240250, 4,
     "fb37c81f0e4a91f28ac009ce2ca5316e9070486afa76888548637e141d74b40a", 182076),  # pragma: allowlist secret
    ("val2017/000000276434.jpg", 276434, 4,
     "f9a0ee581309a7587135f760508c524635196621492b5e1000369ec5abf563ba", 106212),  # pragma: allowlist secret
    ("val2017/000000278705.jpg", 278705, 4,
     "d01c906a85c3f77702bdbf9dc7cedf11310e9aa47c6730927f51d9651dece310", 151666),  # pragma: allowlist secret
    ("val2017/000000279541.jpg", 279541, 5,
     "8ab879660b4c6c2cac0ab32cec3745f3b96ee419050a739c37d29e221adecee4", 217054),  # pragma: allowlist secret
    ("val2017/000000284623.jpg", 284623, 4,
     "b7d443c3ac4cd71881259a33c8d85aa8dc2036de7a70de6d05b25a5aaec51698", 118455),  # pragma: allowlist secret
    ("val2017/000000288882.jpg", 288882, 4,
     "f26b300b60b63e438dd0b7d4448165cf8fc510071810ee062739adf5e509e610", 213576),  # pragma: allowlist secret
    ("val2017/000000292908.jpg", 292908, 4,
     "52f7f41a335b5b9a2ba00858cf8536748739228502d6ca931498e175db74658c", 162860),  # pragma: allowlist secret
    ("val2017/000000304984.jpg", 304984, 5,
     "daf02d9fb5c505f84c9fcbacdadbd7d7f83c2a3c2d7eb13ebb47448f2c8fa3d0", 80205),  # pragma: allowlist secret
    ("val2017/000000306893.jpg", 306893, 4,
     "3314e549507b84baf5d46ee1d042f32865b45e4b382f600445408bb00b7bda7d", 123443),  # pragma: allowlist secret
    ("val2017/000000309678.jpg", 309678, 5,
     "0fe83ac7fa959dd6bfb61a784a9f795fc654448c9ae88f443d7630d00988d44f", 174217),  # pragma: allowlist secret
    ("val2017/000000314182.jpg", 314182, 5,
     "5ada32a5fd65082d93a24e31af732446ee67a38dae1486f523de1476e0aea578", 110568),  # pragma: allowlist secret
    ("val2017/000000348488.jpg", 348488, 5,
     "11d01eec53a9abc31331ac2a73d484e6024e781bcad839f1afc60670462ff1c0", 188273),  # pragma: allowlist secret
    ("val2017/000000350148.jpg", 350148, 4,
     "887b3caf92b74588d54005ebdf8dfbf925af064c64fb0c6ca64549b121684b46", 147236),  # pragma: allowlist secret
    ("val2017/000000353027.jpg", 353027, 4,
     "c96caa6411e3c11b670ada608592d510b95590abd759bf4cfbd2991292dc8a0c", 124649),  # pragma: allowlist secret
    ("val2017/000000372819.jpg", 372819, 4,
     "ba959429e80e0291609b81caa25e1a31abb24a3de0df6c7f1f68dd1649349d47", 203698),  # pragma: allowlist secret
    ("val2017/000000374369.jpg", 374369, 4,
     "96c613c64bc275eabd73b24f2ffccc4b022c85df8c9384054d54d3af4e7f11a5", 88591),  # pragma: allowlist secret
    ("val2017/000000400803.jpg", 400803, 4,
     "30ab2224ea490cdf0d603b6d901e87d964d6fb253657a91949832af2ddc8b585", 217987),  # pragma: allowlist secret
    ("val2017/000000426253.jpg", 426253, 5,
     "fe5caefe53627a713211ee5ca0552c09e11f833a4f49f5f43a4cf6ce4004a436", 127503),  # pragma: allowlist secret
    ("val2017/000000427077.jpg", 427077, 7,
     "87ceae40482a8f050900f5a4181eecfe5de2c8e20531c831938d2b9fe1aadb50", 84641),  # pragma: allowlist secret
    ("val2017/000000430377.jpg", 430377, 5,
     "77d618c8a700daec616d1827bc0afff3fa5b6423670ccf91003506c02f2ee73e", 153785),  # pragma: allowlist secret
    ("val2017/000000451090.jpg", 451090, 5,
     "05bb152e0b9079ae7aeba29569550e911e8fc6de22c5282b6b0527d73b463be0", 217981),  # pragma: allowlist secret
    ("val2017/000000476770.jpg", 476770, 4,
     "d422b950c039d32c351565e096532dd7e13e65301f312493eae8f265f446ddce", 217181),  # pragma: allowlist secret
    ("val2017/000000479126.jpg", 479126, 4,
     "a64293cb5d4bfa0b1e6e1c0603f7a4f9892afd90f353c9ed0b250449818d5d36", 194152),  # pragma: allowlist secret
    ("val2017/000000483667.jpg", 483667, 4,
     "b616500911130fcd278f76b0ec968778c9ac790489d852f972c14f5ac1b0ba0c", 77657),  # pragma: allowlist secret
    ("val2017/000000523175.jpg", 523175, 5,
     "9afa6e90c19eae8ba5efa9aef2e1a74d349552ab57753d7f69e42654118e578a", 123724),  # pragma: allowlist secret
    ("val2017/000000526103.jpg", 526103, 4,
     "aa71fa226702833f76094ef8a732b7592c3227ce008f5647d3ede1bed3bb516e", 218589),  # pragma: allowlist secret
    ("val2017/000000534041.jpg", 534041, 4,
     "226e705f51910ad527f9dc73a4c11ed2b5601aae82ea7f523da689ca243cdddc", 117049),  # pragma: allowlist secret
    ("val2017/000000537991.jpg", 537991, 4,
     "54a0356ad918b76c12aa25e98aadd6720786eade12fe0676f63b802ecddf370c", 121892),  # pragma: allowlist secret
    ("val2017/000000546829.jpg", 546829, 4,
     "777a4b64d474ba0dc0b2f7094dae7b894aa50a5f701e7fda781b45094d27c28f", 167167),  # pragma: allowlist secret
    ("val2017/000000548780.jpg", 548780, 5,
     "8d8b075cbc8bfb5a1767d65683ede1bb389ac0e49d79d6dfc7b3f934e1c263df", 221572),  # pragma: allowlist secret
    ("val2017/000000550322.jpg", 550322, 5,
     "9b1c6ba2505428a1636929921ec7e901afe0c7f24591c51da997d0b1f398b521", 148957),  # pragma: allowlist secret
    ("val2017/000000554291.jpg", 554291, 4,
     "87cfe902780e460e352a5de8b0ced6a8372dc7317aba136279edf3ff4e0527dc", 102865),  # pragma: allowlist secret
    ("val2017/000000566524.jpg", 566524, 4,
     "c355d98afe0f944e0080573f41b2a36b39256afb64de3fce77b62f36f87ed7a9", 264043),  # pragma: allowlist secret
)
# fmt: on
