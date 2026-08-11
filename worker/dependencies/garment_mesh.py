"""Wires an adapter into GenerateGarmentMeshUseCase. Mock for now. Phase 2."""
from worker.usecases.generate_garment_mesh import GenerateGarmentMeshUseCase
from worker.ports.inbound.generate_garment_mesh_port import GenerateGarmentMeshPort
from worker.adapters.mock.mock_mesh_generator import MockMeshGenerator


def get_generate_garment_mesh_usecase() -> GenerateGarmentMeshPort:
    return GenerateGarmentMeshUseCase(generator=MockMeshGenerator())
