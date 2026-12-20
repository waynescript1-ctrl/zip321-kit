/*
 * invoice.js - compare a ZIP 321 payment link with a trusted invoice.
 * A port of zip321/invoice.py: same finding codes, same order, same values;
 * tests/test_web_js.py runs both on zip321/vectors/invoice-vectors.json.
 *
 * Addresses are equal only when their decoded bytes are equal (the upper-case
 * QR form of a Bech32 address equals the lower-case one). A Unified Address is
 * NOT equal to one of its receivers or to another Unified Address sharing a
 * receiver: anyone can wrap a merchant's receiver together with their own
 * Orchard receiver, and a wallet pays the receiver it prefers.
 * MIT License.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory(require("./zip321.js"));
  else root.Zip321Invoice = factory(root.Zip321);
})(typeof self !== "undefined" ? self : this, function (Z) {
  "use strict";
  const I = Z._internal;
  const NETWORKS = ["main", "test", "regtest"];
  const NETWORK_NAMES = { main: "mainnet", test: "testnet", regtest: "regtest" };
  const OK_CODES = ["ALL_MATCH", "MATCH"];
  const NOTE_CODES = ["SHARES_RECEIVER", "AMOUNT_DECIMAL_SHIFT"];
  const MONEY_CODES = ["ADDRESS_DIFFERS", "AMOUNT_DIFFERS", "AMOUNT_MISSING", "ASSET_INSTEAD", "MISSING_RECIPIENT", "EXTRA_RECIPIENT", "NETWORK_DIFFERS"];
  const TC_NAMES = { 0: "p2pkh", 1: "p2sh", 2: "sapling", 3: "orchard" };
  const NONE = "—";

  class InvoiceError extends Error {}

  // ------------------------------------------------------------ addresses
  function addressIdentity(addr) {
    if (addr.includes("1")) {
      try { const [hrp, payload] = I.bech32Decode(addr); return "bech32:" + hrp + ":" + I.hex(payload); } catch (e) { /* not Bech32 */ }
    }
    return "base58:" + I.hex(I.base58checkDecode(addr));
  }

  function readCompact(buf, pos) {
    const first = buf[pos];
    if (first < 0xfd) return [first, pos + 1];
    const size = first === 0xfd ? 2 : first === 0xfe ? 4 : 8;
    let v = 0;
    for (let i = size - 1; i >= 0; i--) v = v * 256 + buf[pos + 1 + i];
    return [v, pos + 1 + size];
  }

  function addressReceivers(addr) {
    const info = Z.decodeAddress(addr);
    if (info.kind === "p2pkh" || info.kind === "p2sh") return { [info.kind]: I.hex(I.base58checkDecode(addr).subarray(2)) };
    const payload = I.bech32Decode(addr)[1];
    if (info.kind === "sapling") return { sapling: I.hex(payload) };
    if (info.kind === "tex") return { p2pkh: I.hex(payload) };
    const raw = I.f4jumbleInv(payload);
    const body = raw.subarray(0, raw.length - 16);
    const out = {};
    let pos = 0;
    while (pos < body.length) {
      let tc, ln;
      [tc, pos] = readCompact(body, pos);
      [ln, pos] = readCompact(body, pos);
      if (TC_NAMES[tc] !== undefined) out[TC_NAMES[tc]] = I.hex(body.subarray(pos, pos + ln));
      pos += ln;
    }
    return out;
  }

  function sharedReceivers(a, b) {
    const ra = addressReceivers(a), rb = addressReceivers(b);
    return ["p2pkh", "p2sh", "sapling", "orchard"].filter((n) => ra[n] !== undefined && ra[n] === rb[n]);
  }

  // ------------------------------------------------------------ link alone (zip321/guard.py looks_like, memo_secret)
  // LOOKALIKE_ADDRESS and MEMO_SECRET look at what the link carries, with the invoice and the payer's
  // saved addresses as the trusted side. Same rules and thresholds as the Python guard.
  // BIP 39 English word list (zip321/_vendor/bip39_english.txt, 2048 words).
  const BIP39 = new Set((
    "abandon ability able about above absent absorb abstract absurd abuse access accident account accuse achieve " +
    "acid acoustic acquire across act action actor actress actual adapt add addict address adjust admit adult " +
    "advance advice aerobic affair afford afraid again age agent agree ahead aim air airport aisle alarm album " +
    "alcohol alert alien all alley allow almost alone alpha already also alter always amateur amazing among amount " +
    "amused analyst anchor ancient anger angle angry animal ankle announce annual another answer antenna antique " +
    "anxiety any apart apology appear apple approve april arch arctic area arena argue arm armed armor army around " +
    "arrange arrest arrive arrow art artefact artist artwork ask aspect assault asset assist assume asthma athlete " +
    "atom attack attend attitude attract auction audit august aunt author auto autumn average avocado avoid awake " +
    "aware away awesome awful awkward axis baby bachelor bacon badge bag balance balcony ball bamboo banana banner " +
    "bar barely bargain barrel base basic basket battle beach bean beauty because become beef before begin behave " +
    "behind believe below belt bench benefit best betray better between beyond bicycle bid bike bind biology bird " +
    "birth bitter black blade blame blanket blast bleak bless blind blood blossom blouse blue blur blush board boat " +
    "body boil bomb bone bonus book boost border boring borrow boss bottom bounce box boy bracket brain brand brass " +
    "brave bread breeze brick bridge brief bright bring brisk broccoli broken bronze broom brother brown brush " +
    "bubble buddy budget buffalo build bulb bulk bullet bundle bunker burden burger burst bus business busy butter " +
    "buyer buzz cabbage cabin cable cactus cage cake call calm camera camp can canal cancel candy cannon canoe " +
    "canvas canyon capable capital captain car carbon card cargo carpet carry cart case cash casino castle casual " +
    "cat catalog catch category cattle caught cause caution cave ceiling celery cement census century cereal " +
    "certain chair chalk champion change chaos chapter charge chase chat cheap check cheese chef cherry chest " +
    "chicken chief child chimney choice choose chronic chuckle chunk churn cigar cinnamon circle citizen city civil " +
    "claim clap clarify claw clay clean clerk clever click client cliff climb clinic clip clock clog close cloth " +
    "cloud clown club clump cluster clutch coach coast coconut code coffee coil coin collect color column combine " +
    "come comfort comic common company concert conduct confirm congress connect consider control convince cook cool " +
    "copper copy coral core corn correct cost cotton couch country couple course cousin cover coyote crack cradle " +
    "craft cram crane crash crater crawl crazy cream credit creek crew cricket crime crisp critic crop cross crouch " +
    "crowd crucial cruel cruise crumble crunch crush cry crystal cube culture cup cupboard curious current curtain " +
    "curve cushion custom cute cycle dad damage damp dance danger daring dash daughter dawn day deal debate debris " +
    "decade december decide decline decorate decrease deer defense define defy degree delay deliver demand demise " +
    "denial dentist deny depart depend deposit depth deputy derive describe desert design desk despair destroy " +
    "detail detect develop device devote diagram dial diamond diary dice diesel diet differ digital dignity dilemma " +
    "dinner dinosaur direct dirt disagree discover disease dish dismiss disorder display distance divert divide " +
    "divorce dizzy doctor document dog doll dolphin domain donate donkey donor door dose double dove draft dragon " +
    "drama drastic draw dream dress drift drill drink drip drive drop drum dry duck dumb dune during dust dutch " +
    "duty dwarf dynamic eager eagle early earn earth easily east easy echo ecology economy edge edit educate effort " +
    "egg eight either elbow elder electric elegant element elephant elevator elite else embark embody embrace " +
    "emerge emotion employ empower empty enable enact end endless endorse enemy energy enforce engage engine " +
    "enhance enjoy enlist enough enrich enroll ensure enter entire entry envelope episode equal equip era erase " +
    "erode erosion error erupt escape essay essence estate eternal ethics evidence evil evoke evolve exact example " +
    "excess exchange excite exclude excuse execute exercise exhaust exhibit exile exist exit exotic expand expect " +
    "expire explain expose express extend extra eye eyebrow fabric face faculty fade faint faith fall false fame " +
    "family famous fan fancy fantasy farm fashion fat fatal father fatigue fault favorite feature february federal " +
    "fee feed feel female fence festival fetch fever few fiber fiction field figure file film filter final find " +
    "fine finger finish fire firm first fiscal fish fit fitness fix flag flame flash flat flavor flee flight flip " +
    "float flock floor flower fluid flush fly foam focus fog foil fold follow food foot force forest forget fork " +
    "fortune forum forward fossil foster found fox fragile frame frequent fresh friend fringe frog front frost " +
    "frown frozen fruit fuel fun funny furnace fury future gadget gain galaxy gallery game gap garage garbage " +
    "garden garlic garment gas gasp gate gather gauge gaze general genius genre gentle genuine gesture ghost giant " +
    "gift giggle ginger giraffe girl give glad glance glare glass glide glimpse globe gloom glory glove glow glue " +
    "goat goddess gold good goose gorilla gospel gossip govern gown grab grace grain grant grape grass gravity " +
    "great green grid grief grit grocery group grow grunt guard guess guide guilt guitar gun gym habit hair half " +
    "hammer hamster hand happy harbor hard harsh harvest hat have hawk hazard head health heart heavy hedgehog " +
    "height hello helmet help hen hero hidden high hill hint hip hire history hobby hockey hold hole holiday hollow " +
    "home honey hood hope horn horror horse hospital host hotel hour hover hub huge human humble humor hundred " +
    "hungry hunt hurdle hurry hurt husband hybrid ice icon idea identify idle ignore ill illegal illness image " +
    "imitate immense immune impact impose improve impulse inch include income increase index indicate indoor " +
    "industry infant inflict inform inhale inherit initial inject injury inmate inner innocent input inquiry insane " +
    "insect inside inspire install intact interest into invest invite involve iron island isolate issue item ivory " +
    "jacket jaguar jar jazz jealous jeans jelly jewel job join joke journey joy judge juice jump jungle junior junk " +
    "just kangaroo keen keep ketchup key kick kid kidney kind kingdom kiss kit kitchen kite kitten kiwi knee knife " +
    "knock know lab label labor ladder lady lake lamp language laptop large later latin laugh laundry lava law lawn " +
    "lawsuit layer lazy leader leaf learn leave lecture left leg legal legend leisure lemon lend length lens " +
    "leopard lesson letter level liar liberty library license life lift light like limb limit link lion liquid list " +
    "little live lizard load loan lobster local lock logic lonely long loop lottery loud lounge love loyal lucky " +
    "luggage lumber lunar lunch luxury lyrics machine mad magic magnet maid mail main major make mammal man manage " +
    "mandate mango mansion manual maple marble march margin marine market marriage mask mass master match material " +
    "math matrix matter maximum maze meadow mean measure meat mechanic medal media melody melt member memory " +
    "mention menu mercy merge merit merry mesh message metal method middle midnight milk million mimic mind minimum " +
    "minor minute miracle mirror misery miss mistake mix mixed mixture mobile model modify mom moment monitor " +
    "monkey monster month moon moral more morning mosquito mother motion motor mountain mouse move movie much " +
    "muffin mule multiply muscle museum mushroom music must mutual myself mystery myth naive name napkin narrow " +
    "nasty nation nature near neck need negative neglect neither nephew nerve nest net network neutral never news " +
    "next nice night noble noise nominee noodle normal north nose notable note nothing notice novel now nuclear " +
    "number nurse nut oak obey object oblige obscure observe obtain obvious occur ocean october odor off offer " +
    "office often oil okay old olive olympic omit once one onion online only open opera opinion oppose option " +
    "orange orbit orchard order ordinary organ orient original orphan ostrich other outdoor outer output outside " +
    "oval oven over own owner oxygen oyster ozone pact paddle page pair palace palm panda panel panic panther paper " +
    "parade parent park parrot party pass patch path patient patrol pattern pause pave payment peace peanut pear " +
    "peasant pelican pen penalty pencil people pepper perfect permit person pet phone photo phrase physical piano " +
    "picnic picture piece pig pigeon pill pilot pink pioneer pipe pistol pitch pizza place planet plastic plate " +
    "play please pledge pluck plug plunge poem poet point polar pole police pond pony pool popular portion position " +
    "possible post potato pottery poverty powder power practice praise predict prefer prepare present pretty " +
    "prevent price pride primary print priority prison private prize problem process produce profit program project " +
    "promote proof property prosper protect proud provide public pudding pull pulp pulse pumpkin punch pupil puppy " +
    "purchase purity purpose purse push put puzzle pyramid quality quantum quarter question quick quit quiz quote " +
    "rabbit raccoon race rack radar radio rail rain raise rally ramp ranch random range rapid rare rate rather " +
    "raven raw razor ready real reason rebel rebuild recall receive recipe record recycle reduce reflect reform " +
    "refuse region regret regular reject relax release relief rely remain remember remind remove render renew rent " +
    "reopen repair repeat replace report require rescue resemble resist resource response result retire retreat " +
    "return reunion reveal review reward rhythm rib ribbon rice rich ride ridge rifle right rigid ring riot ripple " +
    "risk ritual rival river road roast robot robust rocket romance roof rookie room rose rotate rough round route " +
    "royal rubber rude rug rule run runway rural sad saddle sadness safe sail salad salmon salon salt salute same " +
    "sample sand satisfy satoshi sauce sausage save say scale scan scare scatter scene scheme school science " +
    "scissors scorpion scout scrap screen script scrub sea search season seat second secret section security seed " +
    "seek segment select sell seminar senior sense sentence series service session settle setup seven shadow shaft " +
    "shallow share shed shell sheriff shield shift shine ship shiver shock shoe shoot shop short shoulder shove " +
    "shrimp shrug shuffle shy sibling sick side siege sight sign silent silk silly silver similar simple since sing " +
    "siren sister situate six size skate sketch ski skill skin skirt skull slab slam sleep slender slice slide " +
    "slight slim slogan slot slow slush small smart smile smoke smooth snack snake snap sniff snow soap soccer " +
    "social sock soda soft solar soldier solid solution solve someone song soon sorry sort soul sound soup source " +
    "south space spare spatial spawn speak special speed spell spend sphere spice spider spike spin spirit split " +
    "spoil sponsor spoon sport spot spray spread spring spy square squeeze squirrel stable stadium staff stage " +
    "stairs stamp stand start state stay steak steel stem step stereo stick still sting stock stomach stone stool " +
    "story stove strategy street strike strong struggle student stuff stumble style subject submit subway success " +
    "such sudden suffer sugar suggest suit summer sun sunny sunset super supply supreme sure surface surge surprise " +
    "surround survey suspect sustain swallow swamp swap swarm swear sweet swift swim swing switch sword symbol " +
    "symptom syrup system table tackle tag tail talent talk tank tape target task taste tattoo taxi teach team tell " +
    "ten tenant tennis tent term test text thank that theme then theory there they thing this thought three thrive " +
    "throw thumb thunder ticket tide tiger tilt timber time tiny tip tired tissue title toast tobacco today toddler " +
    "toe together toilet token tomato tomorrow tone tongue tonight tool tooth top topic topple torch tornado " +
    "tortoise toss total tourist toward tower town toy track trade traffic tragic train transfer trap trash travel " +
    "tray treat tree trend trial tribe trick trigger trim trip trophy trouble truck true truly trumpet trust truth " +
    "try tube tuition tumble tuna tunnel turkey turn turtle twelve twenty twice twin twist two type typical ugly " +
    "umbrella unable unaware uncle uncover under undo unfair unfold unhappy uniform unique unit universe unknown " +
    "unlock until unusual unveil update upgrade uphold upon upper upset urban urge usage use used useful useless " +
    "usual utility vacant vacuum vague valid valley valve van vanish vapor various vast vault vehicle velvet vendor " +
    "venture venue verb verify version very vessel veteran viable vibrant vicious victory video view village " +
    "vintage violin virtual virus visa visit visual vital vivid vocal voice void volcano volume vote voyage wage " +
    "wagon wait walk wall walnut want warfare warm warrior wash wasp waste water wave way wealth weapon wear weasel " +
    "weather web wedding weekend weird welcome west wet whale what wheat wheel when where whip whisper wide width " +
    "wife wild will win window wine wing wink winner winter wire wisdom wise wish witness wolf woman wonder wood " +
    "wool word work world worry worth wrap wreck wrestle wrist write wrong yard year yellow you young youth zebra " +
    "zero zone zoo "
  ).trim().split(" "));
  const SEED_WORDS = 12, LOOK_PREFIX = 4, LOOK_SUFFIX = 4;
  const BECH32_HRPS = ["u", "utest", "uregtest", "zu", "zutest", "zuregtest", "tu", "tutest", "turegtest", "tex", "textest", "zs", "ztestsapling", "zregtestsapling"];
  const SAPLING_HRP_OF = { main: "zs", test: "ztestsapling", regtest: "zregtestsapling" };
  const T_PREFIX_OF = { "p2pkh:main": [0x1c, 0xb8], "p2sh:main": [0x1c, 0xbd], "p2pkh:test": [0x1d, 0x25], "p2sh:test": [0x1c, 0xba] };
  const BIDI_R = [[0x202a, 0x202e], [0x2066, 0x2069]];
  const INVISIBLE_R = [[0x0000, 0x0008], [0x000b, 0x000c], [0x000e, 0x001f], [0x007f, 0x009f], [0x00ad, 0x00ad], [0x034f, 0x034f],
    [0x061c, 0x061c], [0x115f, 0x1160], [0x17b4, 0x17b5], [0x180b, 0x180f], [0x200b, 0x200f], [0x2060, 0x2064],
    [0x206a, 0x206f], [0x3164, 0x3164], [0xfeff, 0xfeff], [0xffa0, 0xffa0], [0xfff9, 0xfffb], [0x1d173, 0x1d17a], [0xe0000, 0xe007f]];
  const inR = (cp, rs) => rs.some(([lo, hi]) => lo <= cp && cp <= hi);
  const CONFUSABLE = { "а": "a", "в": "b", "е": "e", "к": "k", "м": "m", "н": "h", "о": "o", "р": "p", "с": "c", "т": "t",
    "у": "y", "х": "x", "і": "i", "ј": "j", "ѕ": "s", "ԁ": "d", "һ": "h", "ӏ": "l", "ԛ": "q", "ԝ": "w",
    "α": "a", "ε": "e", "ι": "i", "κ": "k", "ν": "v", "ο": "o", "ρ": "p", "τ": "t", "υ": "u", "χ": "x" };
  const WORD_RE = /[\p{L}\p{Nl}\p{No}]+/gu;
  const B64_RE = /^[A-Za-z0-9+/_-]{24,}={0,2}$/;
  const HEX_RE = /^(?:[0-9a-fA-F]{2}){12,}$/;
  const KEY_RE = new RegExp(
    "secret-extended-key-(?:main|test|regtest)1|(?:uview|uivk)(?:test|regtest)?1[02-9ac-hj-np-z]{20,}" +
    "|zx(?:view|views|viewtestsapling)[a-z]*1[02-9ac-hj-np-z]{20,}|zivk[a-z]*1[02-9ac-hj-np-z]{20,}" +
    "|(?<![0-9A-Za-z])[xt]prv[1-9A-HJ-NP-Za-km-z]{100,}" +
    "|(?<![0-9A-Za-z])[5KLc9][1-9A-HJ-NP-Za-km-z]{50,51}(?![0-9A-Za-z])", "i");
  const WS = "[\\t\\n\\v\\f\\r \\x1c-\\x1f\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000]";
  const STRIP_RE = new RegExp("^" + WS + "+|" + WS + "+$", "g"); // what Python str.strip() removes

  function cleanText(text) {
    let out = "";
    for (const ch of text) { const cp = ch.codePointAt(0); out += inR(cp, BIDI_R) || inR(cp, INVISIBLE_R) ? " " : ch; }
    return out.normalize("NFKC");
  }
  function seedRun(text) {
    let best = 0, run = 0;
    for (let w of cleanText(text).match(WORD_RE) || []) {
      w = w.toLowerCase();
      if (/[a-z]/.test(w)) w = Array.from(w, (c) => CONFUSABLE[c] || c).join("");
      run = BIP39.has(w) ? run + 1 : 0;
      if (run > best) best = run;
    }
    return best;
  }
  const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  function b64Loose(s) { // base64.b64decode(s + padding, validate=True): unused bits are not checked
    if (s.length % 4 === 1) return null;
    const out = [];
    let acc = 0, bits = 0;
    for (const c of s) {
      acc = ((acc << 6) | B64.indexOf(c)) & 0xffffff;
      bits += 6;
      if (bits >= 8) { bits -= 8; out.push((acc >> bits) & 255); }
    }
    return Uint8Array.from(out);
  }
  function unwrapped(text) {
    const out = [text], t = text.replace(STRIP_RE, ""), raws = [];
    if (HEX_RE.test(t)) raws.push(I.fromHex(t.toLowerCase()));
    if (B64_RE.test(t)) { const b = b64Loose(t.replace(/=+$/, "").replace(/-/g, "+").replace(/_/g, "/")); if (b) raws.push(b); }
    for (const raw of raws) {
      try { out.push(new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(raw)); } catch (e) { /* not text */ }
    }
    return out;
  }
  /** What secret `text` carries, in words, or null (guard.memo_secret). */
  function memoSecret(text) {
    const ts = unwrapped(text);
    for (let i = 0; i < ts.length; i++) {
      const run = seedRun(ts[i]);
      if (run >= SEED_WORDS) return run + " BIP 39 seed words in a row" + (i === 0 ? "" : " (after decoding base64/hex)");
    }
    for (const t of ts) {
      const m = KEY_RE.exec(cleanText(t));
      if (m) return "a spending, viewing or private key (" + m[0].slice(0, 16) + "...)";
    }
    return null;
  }

  // the receivers a payment can reach, as sorted "kind:hex" (guard.receivers: unknown items kept, metadata skipped)
  function receiverSet(addr) {
    const info = Z.decodeAddress(addr);
    if (info.kind === "p2pkh" || info.kind === "p2sh") return [info.kind + ":" + I.hex(I.base58checkDecode(addr).subarray(2))];
    const payload = I.bech32Decode(addr)[1];
    if (info.kind === "sapling") return ["sapling:" + I.hex(payload)];
    if (info.kind === "tex") return ["p2pkh:" + I.hex(payload)];
    const raw = I.f4jumbleInv(payload);
    const body = raw.subarray(0, raw.length - 16);
    const out = new Set();
    let pos = 0;
    while (pos < body.length) {
      let tc, ln;
      [tc, pos] = readCompact(body, pos);
      [ln, pos] = readCompact(body, pos);
      const value = I.hex(body.subarray(pos, pos + ln));
      pos += ln;
      if (tc >= 0xc0 && tc <= 0xfc) continue;
      out.add((TC_NAMES[tc] !== undefined ? TC_NAMES[tc] : "unknown-0x" + tc.toString(16).toUpperCase()) + ":" + value);
    }
    return Array.from(out).sort();
  }
  function spellings(address, recv, network) {
    const out = [address];
    for (const r of recv) {
      const [kind, hx] = r.split(":");
      if (kind === "sapling") out.push(I.bech32Encode(SAPLING_HRP_OF[network], I.fromHex(hx), "bech32"));
      else if (kind === "p2pkh" || kind === "p2sh") {
        const prefix = T_PREFIX_OF[kind + ":" + (network === "regtest" ? "test" : network)];
        out.push(I.base58checkEncode(Uint8Array.from(prefix.concat(Array.from(I.fromHex(hx))))));
      }
    }
    return Array.from(new Set(out));
  }
  function visibleParts(address) {
    const low = address.toLowerCase(), k = low.lastIndexOf("1");
    if (k >= 0 && BECH32_HRPS.includes(low.slice(0, k))) return [low.slice(0, k + 1), low.slice(k + 1)];
    return [address.slice(0, 2), address.slice(2)];
  }
  /** [shared leading, shared trailing] characters after the visible prefix (guard.lookalike). */
  function lookalike(candidate, known) {
    const [p1, d1] = visibleParts(candidate), [p2, d2] = visibleParts(known);
    if (p1 !== p2 || d1 === d2) return [0, 0];
    const n = Math.min(d1.length, d2.length);
    let lead = 0;
    while (lead < n && d1[lead] === d2[lead]) lead++;
    let trail = 0;
    while (trail < n - lead && d1[d1.length - 1 - trail] === d2[d2.length - 1 - trail]) trail++;
    return [lead, trail];
  }
  const sameSet = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
  /** [saved address, lead, trail] for the saved address `candidate` imitates best, or null (guard.looks_like). */
  function looksLike(candidate, saved) {
    let candRecv;
    try { candRecv = receiverSet(candidate); } catch (e) { return null; }
    let best = null;
    for (const known of saved) {
      let info, recv;
      try { info = Z.decodeAddress(known); recv = receiverSet(known); } catch (e) { continue; }
      if (sameSet(candRecv, recv)) return null;
      for (const sp of spellings(known, recv, info.network)) {
        const [lead, trail] = lookalike(candidate, sp);
        if ((lead >= LOOK_PREFIX || trail >= LOOK_SUFFIX) && (best === null || lead + trail > best[1] + best[2])) best = [known, lead, trail];
      }
    }
    return best;
  }
  function linkAlone(pays, ids, lines, known) {
    const trusted = Array.from(new Set(lines.map((l) => l.address).concat(known)));
    const trustedIds = new Set(lines.map((l) => l.identity));
    for (const k of known) { try { trustedIds.add(addressIdentity(k)); } catch (e) { /* not an address */ } }
    const out = [];
    pays.forEach((p, k) => {
      const pos = k + 1;
      if (!trustedIds.has(ids[k])) {
        const hit = looksLike(p.address, trusted);
        if (hit) out.push(F("LOOKALIKE_ADDRESS", null, pos, { payment: String(pos), got_full: p.address, known_full: hit[0], lead: String(hit[1]), trail: String(hit[2]), prefix: visibleParts(p.address)[0] }));
      }
      let text = null;
      if (p.memo !== null) { try { text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(p.memo); } catch (e) { text = null; } }
      const what = text ? memoSecret(text) : null;
      if (what) out.push(F("MEMO_SECRET", null, pos, { payment: String(pos), what }));
    });
    return out;
  }

  // ------------------------------------------------------------ invoice
  function memoText(m) {
    if (m === null) return NONE;
    try { return JSON.stringify(new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(m)); } catch (e) { return "0x" + I.hex(m); }
  }

  function loadInvoice(data) {
    if (typeof data === "string") {
      try { data = JSON.parse(data.replace(/^\uFEFF/, "")); } catch (e) { throw new InvoiceError("the invoice is not valid JSON: " + e.message); }
    }
    if (Array.isArray(data)) data = { payments: data };
    if (!data || typeof data !== "object" || !Array.isArray(data.payments) || !data.payments.length) {
      throw new InvoiceError('the invoice must be an object with a non-empty "payments" list');
    }
    const topNet = data.network === undefined ? null : data.network;
    if (topNet !== null && !NETWORKS.includes(topNet)) throw new InvoiceError('"network" must be one of ' + NETWORKS.join(", "));
    const allowed = ["address", "amount", "memo", "memo_hex", "label", "network"];
    const lines = data.payments.map((p, k) => {
      const where = "payment " + (k + 1);
      if (!p || typeof p !== "object" || typeof p.address !== "string") throw new InvoiceError(where + ': needs an "address" string');
      const unknown = Object.keys(p).filter((x) => !allowed.includes(x)).sort();
      if (unknown.length) throw new InvoiceError(where + ": unknown field(s) " + unknown.join(", "));
      let info;
      try { info = Z.decodeAddress(p.address); } catch (e) { if (e instanceof Z.Zip321Error) throw new InvoiceError(where + ": " + e.code); throw e; }
      const net = p.network === undefined ? topNet : p.network;
      if (net !== null && !NETWORKS.includes(net)) throw new InvoiceError(where + ': "network" must be one of ' + NETWORKS.join(", "));
      if (net !== null && net !== info.network) throw new InvoiceError(where + ": the address is for " + info.network + ", the invoice says " + net);
      let amount = null;
      if (p.amount !== undefined && p.amount !== null) {
        if (typeof p.amount !== "string") throw new InvoiceError(where + ': write the amount as a string, e.g. "0.1" (JSON numbers are not exact)');
        try { amount = Z.parseAmount(p.amount); } catch (e) { if (e instanceof Z.Zip321Error) throw new InvoiceError(where + ": amount " + JSON.stringify(p.amount) + ": " + e.code); throw e; }
      }
      if (p.memo !== undefined && p.memo_hex !== undefined) throw new InvoiceError(where + ': give "memo" or "memo_hex", not both');
      let memo = null;
      if (p.memo !== undefined) {
        if (typeof p.memo !== "string") throw new InvoiceError(where + ': "memo" must be text');
        memo = new TextEncoder().encode(p.memo);
      } else if (p.memo_hex !== undefined) {
        if (typeof p.memo_hex !== "string" || !/^([0-9a-fA-F]{2})*$/.test(p.memo_hex)) throw new InvoiceError(where + ': "memo_hex" is not hex');
        memo = I.fromHex(p.memo_hex.toLowerCase());
      }
      if (memo !== null && memo.length > 512) throw new InvoiceError(where + ": the memo is longer than 512 bytes");
      const label = p.label === undefined ? null : p.label;
      if (label !== null && typeof label !== "string") throw new InvoiceError(where + ': "label" must be text');
      return { line: k + 1, address: p.address, amountZat: amount, memo, memoGiven: p.memo !== undefined || p.memo_hex !== undefined, label, network: info.network, identity: addressIdentity(p.address) };
    });
    if (new Set(lines.map((l) => l.network)).size > 1) throw new InvoiceError("the invoice mixes networks; one payment request cannot pay both");
    return lines;
  }

  // ------------------------------------------------------------ comparison
  // [factor, "more"|"less"] when `got` is `expected` with the decimal point moved (0.012 for 0.0012), else null
  function decimalShift(expected, got) {
    if (expected <= 0n || got <= 0n || expected === got) return null;
    const big = expected > got ? expected : got, small = expected > got ? got : expected;
    if (big % small !== 0n) return null;
    let q = big / small;
    const factor = q;
    while (q % 10n === 0n) q /= 10n;
    if (q !== 1n) return null;
    return [factor, got > expected ? "more" : "less"];
  }
  const amt = (z) => (z === null ? NONE : Z.formatAmount(z));
  const eqBytes = (a, b) => (a === null || b === null ? a === b : a.length === b.length && a.every((x, i) => x === b[i]));
  function F(code, line, payment, values) { return { code, ok: OK_CODES.includes(code), line: line === undefined ? null : line, payment: payment === undefined ? null : payment, values: values || {} }; }

  /** `known`: addresses the payer trusts besides the invoice (saved addresses), for LOOKALIKE_ADDRESS. */
  function checkInvoice(uri, invoice, known) {
    known = (known || []).filter((k) => typeof k === "string" && k);
    const lines = loadInvoice(invoice);
    const network = lines[0].network;
    let req;
    try { req = Z.parse(uri, { network: null }); } catch (e) {
      if (!(e instanceof Z.Zip321Error)) throw e;
      const values = { error: e.code };
      if (e.param) values.param = e.param;
      return { ok: false, findings: [F("LINK_INVALID", null, null, values)], rows: [], warnings: [] };
    }
    const pays = req.payments;
    const ids = pays.map((p) => addressIdentity(p.address));
    const findings = [];
    pays.forEach((p, k) => { if (p.info.network !== network) findings.push(F("NETWORK_DIFFERS", null, k + 1, { addr: p.address, exp: network, got: p.info.network })); });

    const pair = new Map(), used = new Set();
    const take = (pred) => {
      lines.forEach((ln, li) => {
        if (pair.has(li)) return;
        for (let pi = 0; pi < pays.length; pi++) {
          if (!used.has(pi) && pred(ln, pi, pays[pi])) { pair.set(li, pi); used.add(pi); break; }
        }
      });
    };
    take((ln, pi, p) => ids[pi] === ln.identity && p.amountZat === ln.amountZat);
    take((ln, pi) => ids[pi] === ln.identity);
    take((ln, pi, p) => sharedReceivers(ln.address, p.address).length > 0);
    take((ln, pi, p) => ln.amountZat !== null && p.amountZat === ln.amountZat);

    const rows = [];
    lines.forEach((ln, li) => {
      if (!pair.has(li)) {
        findings.push(F("MISSING_RECIPIENT", ln.line, null, { addr: ln.address, exp: amt(ln.amountZat) }));
        rows.push({ line: ln.line, payment: null, expected_address: ln.address, expected_amount: amt(ln.amountZat), actual_address: null, actual_amount: null, status: "missing" });
        return;
      }
      const pi = pair.get(li), p = pays[pi], pos = pi + 1, before = findings.length;
      if (ids[pi] !== ln.identity) {
        findings.push(F("ADDRESS_DIFFERS", ln.line, pos, { exp_addr: ln.address, got_addr: p.address }));
        const shared = sharedReceivers(ln.address, p.address);
        if (shared.length) findings.push(F("SHARES_RECEIVER", ln.line, pos, { recv: shared.join(", ") }));
      }
      if (ln.amountZat !== null && p.amountZat !== ln.amountZat) {
        const v = { addr: ln.address, exp: amt(ln.amountZat) };
        if (p.asset !== null) findings.push(F("ASSET_INSTEAD", ln.line, pos, v));
        else if (p.amountZat === null) findings.push(F("AMOUNT_MISSING", ln.line, pos, v));
        else {
          findings.push(F("AMOUNT_DIFFERS", ln.line, pos, Object.assign({}, v, { got: amt(p.amountZat) })));
          const shift = decimalShift(ln.amountZat, p.amountZat);
          if (shift) findings.push(F("AMOUNT_DECIMAL_SHIFT", ln.line, pos, { exp: v.exp, got: amt(p.amountZat), factor: shift[0].toString(), dir: shift[1] }));
        }
      }
      if (ln.memoGiven && !eqBytes(p.memo, ln.memo)) findings.push(F("MEMO_DIFFERS", ln.line, pos, { addr: ln.address, exp: memoText(ln.memo), got: memoText(p.memo) }));
      if (ln.label !== null && p.label !== ln.label) findings.push(F("LABEL_DIFFERS", ln.line, pos, { exp: JSON.stringify(ln.label), got: p.label === null ? NONE : JSON.stringify(p.label) }));
      const same = findings.length === before;
      if (same) findings.push(F("MATCH", ln.line, pos, { addr: ln.address, exp: amt(ln.amountZat) }));
      rows.push({ line: ln.line, payment: pos, expected_address: ln.address, expected_amount: amt(ln.amountZat), actual_address: p.address, actual_amount: amt(p.amountZat), status: same ? "match" : "differs" });
    });
    pays.forEach((p, pi) => {
      if (used.has(pi)) return;
      findings.push(F("EXTRA_RECIPIENT", null, pi + 1, { addr: p.address, got: amt(p.amountZat) }));
      rows.push({ line: null, payment: pi + 1, expected_address: null, expected_amount: null, actual_address: p.address, actual_amount: amt(p.amountZat), status: "extra" });
    });

    findings.push(...linkAlone(pays, ids, lines, known));
    const differs = findings.some((f) => !f.ok);
    const money = findings.some((f) => MONEY_CODES.includes(f.code));
    if (lines.every((l) => l.amountZat !== null) && pays.every((p) => p.amountZat !== null)) {
      const expTotal = lines.reduce((s, l) => s + l.amountZat, 0n);
      const gotTotal = pays.reduce((s, p) => s + p.amountZat, 0n);
      if (expTotal !== gotTotal) findings.push(F("TOTAL_DIFFERS", null, null, { exp: amt(expTotal), got: amt(gotTotal) }));
      else if (money) findings.push(F("SAME_TOTAL_DIFFERENT_SPLIT", null, null, { total: amt(expTotal) }));
      else if (!differs) findings.unshift(F("ALL_MATCH", null, null, { n: String(lines.length), total: amt(expTotal) }));
    } else if (!differs) findings.unshift(F("ALL_MATCH", null, null, { n: String(lines.length), total: NONE }));
    // text safety warnings (zip321/textsafety.py): shown next to the result, they do not change ok
    return { ok: findings.every((f) => f.ok), findings, rows, warnings: Z.textSafetyIssues(req) };
  }

  // ------------------------------------------------------------ messages
  const short = (a) => (a.length <= 22 ? a : a.slice(0, 12) + "…" + a.slice(-6));
  // the "{same}" part of LOOKALIKE_ADDRESS (zip321/invoice.py _SAME)
  const SAME = {
    en: ["first {lead} characters after '{prefix}'", "last {trail} characters", " and "],
    ru: ["первые {lead} символов после '{prefix}'", "последние {trail} символов", " и "],
    kk: ["'{prefix}' кейінгі алғашқы {lead} таңба", "соңғы {trail} таңба", " және "],
  };
  /** Fill a message template. `messages` is Zip321I18N.INVOICE, `errors` is Zip321I18N.ERRORS. */
  function render(f, lang, messages, errors) {
    const tr = f.code === "AMOUNT_DECIMAL_SHIFT" && f.values.dir === "less" ? messages[f.code + "_LESS"] : messages[f.code];
    let text = tr[lang] || tr.en;
    const vals = Object.assign({}, f.values);
    if (f.line !== null) vals.line = String(f.line);
    for (const k of ["addr", "exp_addr", "got_addr"]) if (vals[k] !== undefined) vals[k] = short(vals[k]);
    if (f.code === "LINK_INVALID") { const e = errors[vals.error] || {}; vals.reason = e[lang] || e.en || vals.error; }
    if (f.code === "LOOKALIKE_ADDRESS") {
      const [first, last, join] = SAME[lang] || SAME.en;
      const fill = (s) => s.split("{lead}").join(f.values.lead).split("{trail}").join(f.values.trail).split("{prefix}").join(f.values.prefix);
      vals.same = [f.values.lead !== "0" ? fill(first) : "", f.values.trail !== "0" ? fill(last) : ""].filter((x) => x).join(join);
    }
    if (f.code === "NETWORK_DIFFERS") { vals.exp = NETWORK_NAMES[vals.exp]; vals.got = NETWORK_NAMES[vals.got]; }
    for (const [k, v] of Object.entries(vals)) text = text.split("{" + k + "}").join(v);
    return text;
  }

  return { checkInvoice, loadInvoice, render, decimalShift, addressIdentity, sharedReceivers, InvoiceError, NOTE_CODES, memoSecret, looksLike, lookalike, seedRun, BIP39_WORDS: BIP39 };
});
