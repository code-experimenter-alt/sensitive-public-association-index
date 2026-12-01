# Design-only runtime probes; do not replace the classical-FP64 contract.
import numpy as np

def runtime_guard():
    def val(bits):
        return np.array([bits], dtype=np.uint64).view(np.float64)
    def expect(label, actual, bits):
        a = np.asarray(actual)
        if a.dtype != np.float64 or a.size != 1:
            raise ArithmeticError(label + ": not scalar binary64")
        if int(a.reshape(1).view(np.uint64)[0]) != bits:
            raise ArithmeticError(label + ": wrong result bits")
    f = np.finfo(np.float64)
    if f.bits != 64 or f.nmant != 52 or f.maxexp != 1024:
        raise ArithmeticError("binary64 format required")
    one, two = val(0x3ff0000000000000), val(0x4000000000000000)
    half = val(0x3fe0000000000000)
    u, hu = val(0x3ca0000000000000), val(0x3c9000000000000)
    tiny, sub = val(0x0010000000000000), val(1)
    with np.errstate(all="ignore"):
        expect("nearest upper tie", np.add(one, u), 0x3ff0000000000000)
        expect("nearest lower tie", np.subtract(one, hu), 0x3ff0000000000000)
        expect("normal multiply", np.multiply(one, two), 0x4000000000000000)
        expect("normal divide", np.divide(one, two), 0x3fe0000000000000)
        expect("underflow multiply", np.multiply(tiny, half), 0x0008000000000000)
        expect("underflow divide", np.divide(tiny, two), 0x0008000000000000)
        expect("subnormal multiply", np.multiply(sub, one), 1)
        expect("subnormal divide", np.divide(sub, one), 1)
        A, B = np.zeros((32, 32)), np.zeros((32, 32))
        A[0, 0], A[0, 1] = sub[0], sub[0]
        B[0, 0], B[1, 0] = one[0], one[0]
        expect("BLAS subnormal sum", (A @ B)[0:1, 0:1], 2)
        A.fill(0.0); B.fill(0.0)
        A[0, 0], B[0, 0] = tiny[0], half[0]
        expect("BLAS subnormal product", (A @ B)[0:1, 0:1], 0x0008000000000000)
        A[0, 0], B[0, 0] = val(0x3ff0000000001000)[0], one[0]
        expect("BLAS mantissa retention", (A @ B)[0:1, 0:1], 0x3ff0000000001000)
    return {"numpy": np.__version__, "dynamic_checks": "passed",
            "contract": "round-to-nearest binary64; gradual underflow; classical matmul",
            "limitation": "probes do not prove every backend algorithm; pin FP64 backend"}
