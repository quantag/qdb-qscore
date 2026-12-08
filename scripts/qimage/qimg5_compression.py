import numpy as np
from PIL import Image
import sys
from numpy.linalg import eigh

def load_grayscale_image(path):
    img = Image.open(path).convert("L")
    return np.array(img).astype(float)

def normalize_to_amplitudes(data):
    vec = data.flatten()
    norm = np.linalg.norm(vec)
    if norm == 0:
        raise ValueError("Zero vector in image")
    return vec / norm, data.shape

def perform_qpca(amplitudes):
    rho = np.outer(amplitudes, amplitudes.conj())
    eigvals, eigvecs = eigh(rho)
    eigvals = eigvals[::-1]
    eigvecs = eigvecs[:, ::-1]
    return eigvals, [eigvecs[:, i].real for i in range(len(eigvals))]

def reconstruct_image(components, weights, shape, k=None):
    recon = np.zeros_like(components[0])
    use_k = k if k is not None else len(weights)
    for i in range(use_k):
        recon += weights[i] * components[i]
    recon = recon.reshape(shape)
    recon = np.clip(recon, 0, 1)
    return (recon * 255).astype(np.uint8)

def auto_levels(image_array):
    min_val = image_array.min()
    max_val = image_array.max()
    if max_val - min_val < 1e-9:
        return np.zeros_like(image_array, dtype=np.uint8)
    scaled = (image_array - min_val) / (max_val - min_val) * 255
    return scaled.astype(np.uint8)

def save_overlay(component, index, shape):
    img = component.reshape(shape)
    img = (img - img.min()) / (img.max() - img.min() + 1e-9) * 255
    img = img.astype(np.uint8)
    Image.fromarray(img).save(f"component_{index+1}_overlay.png")

def compute_mse(a, b):
    return np.mean((a.astype(float) - b.astype(float))**2)

def main():
    if len(sys.argv) < 2:
        print("Usage: python pca_overlay.py input_image.png")
        sys.exit(1)

    image_path = sys.argv[1]
    img_data = load_grayscale_image(image_path)
    amplitudes, shape = normalize_to_amplitudes(img_data)

    eigvals, components = perform_qpca(amplitudes)
    total_energy = np.sum(eigvals)
    cumulative = np.cumsum(eigvals)
    compressed_k = np.searchsorted(cumulative, 0.95 * total_energy) + 1

    print(f"Original components: {len(eigvals)}")
    print(f"Using top {compressed_k} components (95% energy)")

    # Full reconstruction
    recon = reconstruct_image(components, eigvals, shape)
    Image.fromarray(recon).save("reconstructed.png")
    Image.fromarray(auto_levels(recon.astype(float))).save("reconstructed2.png")

    # Compressed reconstruction
    recon_c = reconstruct_image(components, eigvals, shape, k=compressed_k)
    Image.fromarray(recon_c).save("compressed.png")
    Image.fromarray(auto_levels(recon_c.astype(float))).save("compressed2.png")

    # Overlays
    for i in range(min(6, len(components))):
        save_overlay(components[i], i, shape)

    # Quality metric
    mse = compute_mse(img_data, recon_c)
    print(f"Compressed MSE: {mse:.2f}")

    print("Saved files:")
    print(" - reconstructed.png / reconstructed2.png")
    print(" - compressed.png / compressed2.png")
    for i in range(min(6, len(components))):
        print(f" - component_{i+1}_overlay.png")

if __name__ == "__main__":
    main()
