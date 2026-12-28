# EfficientAI Enterprise License

Copyright (c) 2026 EfficientAI.tech

## Terms

Enterprise product capabilities ship in the private
`EfficientAI-tech/efficientAI-enterprise` build. They are **not** unlocked by
placing a JWT in a public EfficientAI checkout or public Docker image.

The public image ignores `EFFICIENTAI_LICENSE`. Moved features are absent from
that build. Open-source usage limits still apply.

### Permitted Use

You may run the private enterprise image **only** if you hold a valid
EfficientAI Enterprise license key issued by EfficientAI.cloud.

A valid license grants you the right to:

- Deploy and run the private enterprise image in your own infrastructure
- Use the enterprise features encoded in your license
- Modify enterprise code for internal use within the scope of your license

### Restrictions

Without a valid enterprise license, you may **not**:

- Use, copy, modify, or distribute the private enterprise image or source
- Circumvent license checks in the private edition
- Sublicense, sell, or redistribute the private enterprise build

### Running Enterprise

Open-source `eai start` in this repository does **not** read the license.
Run the private enterprise image from GHCR or Amazon ECR, or install from
`efficientAI-enterprise` and use `eai start-all` from that virtualenv. Steps:
https://docs.efficientai.cloud/docs/enterprise/

### License Keys

Enterprise license keys are JWT tokens signed by EfficientAI. Set them on the
**private** deployment via:

- Environment variable: `EFFICIENTAI_LICENSE`
- Config file: `license.key` in `config.yml`

Keys are available by contacting the EfficientAI team:

- **Email:** sales@efficientai.com / aadhar@efficientai.cloud
- **Website:** https://efficientai.cloud

### Disclaimer

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
