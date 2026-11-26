# Third-party notices

Model weights the worker runs but does not ship in this repository. Each is downloaded by
`scripts/fetch_model_weights.py` from its pinned source (manifest: `AGENTS/TECH_STACK.md` §3.2). Their
licences require the notices below to accompany any copy.

## FashionCLIP 2.0 (garment classifier)

- Source: <https://huggingface.co/patrickjohncyh/fashion-clip>, revision `7e3ba62ce16b379a1ab479346b66f192e76f51b7`
  (ONNX export: `onnx/model.onnx`, `onnx/tokenizer.json`, `onnx/preprocessor_config.json`)
- Paper: Chia et al., "Contrastive language and vision learning of general fashion concepts",
  *Scientific Reports* (2022), <https://www.nature.com/articles/s41598-022-23052-9>
- Licence: MIT

```text
MIT License

Copyright (c) 2023 Patrick John Chia

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
