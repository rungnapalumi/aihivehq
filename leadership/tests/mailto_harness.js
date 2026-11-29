const path = require('path');
const I = require(path.join(__dirname, '..', '..', 'site', 'leadership', 'assets', 'inquiry.js'));
const cmd = JSON.parse(process.argv[2]);
const out = {};
if (cmd.op === 'mailto') out.url = I.buildMailto(cmd.data);
if (cmd.op === 'validate') out.errors = I.validate(cmd.data, cmd.today);
out.recipient = I.RECIPIENT;
process.stdout.write(JSON.stringify(out));
