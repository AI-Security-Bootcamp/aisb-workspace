import { put_buffers, remove_buffers } from "@jupyter-widgets/base/lib/utils";
import { describe, expect, it } from "vitest";
import { base64ToBytes, bytesToBase64 } from "./buffers";

const bytesOf = (view: DataView) => [...new Uint8Array(view.buffer, view.byteOffset, view.byteLength)];

describe("base64 and bytes", () => {
  it("decodes base64 into the bytes it stands for", () => {
    expect(bytesOf(base64ToBytes("AAEC/w=="))).toEqual([0, 1, 2, 255]);
    expect(base64ToBytes("").byteLength).toBe(0);
  });

  it("encodes a buffer, and only the viewed part of a larger one", () => {
    const bytes = new Uint8Array([9, 0, 1, 2, 255, 9]);

    expect(bytesToBase64(new Uint8Array([0, 1, 2, 255]).buffer)).toBe("AAEC/w==");
    expect(bytesToBase64(bytes.subarray(1, 5))).toBe("AAEC/w==");
    expect(bytesToBase64(new DataView(bytes.buffer, 1, 4))).toBe("AAEC/w==");
  });

  it("round-trips a buffer too large to convert in one go", () => {
    const large = Uint8Array.from({ length: 200_000 }, (_, index) => index % 251);

    expect(bytesOf(base64ToBytes(bytesToBase64(large)))).toEqual([...large]);
  });
});

describe("with the widget library's buffer_paths", () => {
  it("puts each decoded buffer where its path says", () => {
    const state = {
      value: null,
      layers: [
        { name: "a", image: null },
        { name: "b", image: null },
      ],
    };
    const buffers = ["AQI=", "AwQF"].map(base64ToBytes);

    put_buffers(state, [["layers", 1, "image"], ["value"]], buffers);

    expect(bytesOf(state.layers[1].image as unknown as DataView)).toEqual([1, 2]);
    expect(bytesOf(state.value as unknown as DataView)).toEqual([3, 4, 5]);
    expect(state.layers[0].image).toBeNull();
  });

  it("sends the buffers the library takes out of a state, in the order of their paths", () => {
    const { state, buffer_paths, buffers } = remove_buffers({
      value: new DataView(new Uint8Array([3, 4, 5]).buffer),
      nested: { image: new DataView(new Uint8Array([1, 2]).buffer) },
      label: "x",
    });

    expect(state).toEqual({ nested: {}, label: "x" });
    expect(buffer_paths).toEqual([["value"], ["nested", "image"]]);
    expect(buffers.map(bytesToBase64)).toEqual(["AwQF", "AQI="]);
  });
});
