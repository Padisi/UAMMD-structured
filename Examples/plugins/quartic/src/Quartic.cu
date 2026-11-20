// Example UAMMD-structured plugin: an anharmonic (quartic) bond.
//
// It is written exactly like a Bond2 of the core (see
// structured/src/Interactor/Bonds/Bond2/Harmonic.cu). The only differences:
//   - it lives outside the project and is compiled into its own .so,
//   - UAMMD_STRUCTURED_PLUGIN(...) appears once in the plugin.

#include "System/ExtendedSystem.cuh"
#include "GlobalData/GlobalData.cuh"
#include "ParticleData/ExtendedParticleData.cuh"
#include "ParticleData/ParticleGroup.cuh"

#include "Interactor/Bonds/BondsInteractor.cuh"
#include "Interactor/Bonds/Bond2/Bond2.cuh"
#include "Interactor/InteractorFactory.cuh"

#include "Utils/Plugins/Plugin.cuh"

UAMMD_STRUCTURED_PLUGIN("quartic", "0.1.0")

namespace uammd{
namespace structured{
namespace Potentials{
namespace Bond2{

    struct Quartic_{

        struct ComputationalData{
            real4* pos;
            Box    box;
        };

        struct StorageData{};

        struct BondParameters{
            real K2;
            real K4;
            real r0;
        };

        static __host__ ComputationalData getComputationalData(std::shared_ptr<GlobalData>    gd,
                                                               std::shared_ptr<ParticleGroup> pg,
                                                               const StorageData&  storage,
                                                               const Computables& computables,
                                                               const cudaStream_t& st){
            ComputationalData computational;
            std::shared_ptr<ParticleData> pd = pg->getParticleData();
            computational.pos = pd->getPos(access::location::gpu, access::mode::read).raw();
            computational.box = gd->getEnsemble()->getBox();
            return computational;
        }

        static __host__ StorageData getStorageData(std::shared_ptr<GlobalData>    gd,
                                                   std::shared_ptr<ParticleGroup> pg,
                                                   DataEntry& data){
            return StorageData();
        }

        template<typename T>
        static __host__ BondParameters processBondParameters(std::shared_ptr<GlobalData> gd,
                                                             std::map<std::string,T>& bondParametersMap){
            BondParameters param;
            param.K2 = bondParametersMap.at("K2");
            param.K4 = bondParametersMap.at("K4");
            param.r0 = bondParametersMap.at("r0");
            return param;
        }

        // U(r) = K2/2 (r-r0)^2 + K4/4 (r-r0)^4
        static inline __device__ real energy(int index_i, int index_j,
                                             int currentParticleIndex,
                                             const ComputationalData &computational,
                                             const BondParameters   &bondParam){
            const real3 posi = make_real3(computational.pos[index_i]);
            const real3 posj = make_real3(computational.pos[index_j]);
            const real3 rij  = computational.box.apply_pbc(posj-posi);

            const real dr  = sqrt(dot(rij, rij)) - bondParam.r0;
            const real dr2 = dr*dr;
            return real(0.5)*bondParam.K2*dr2 + real(0.25)*bondParam.K4*dr2*dr2;
        }

        // Force on i: U'(r) rij/r (rij = rj - ri); on j the opposite.
        static inline __device__ real3 force(int index_i, int index_j,
                                             int currentParticleIndex,
                                             const ComputationalData &computational,
                                             const BondParameters   &bondParam){
            const real3 posi = make_real3(computational.pos[index_i]);
            const real3 posj = make_real3(computational.pos[index_j]);
            const real3 rij  = computational.box.apply_pbc(posj-posi);

            const real r  = sqrt(dot(rij, rij));
            if (r == real(0.0)) return make_real3(0.0);
            const real dr = r - bondParam.r0;
            const real dUdr = bondParam.K2*dr + bondParam.K4*dr*dr*dr;

            real3 f = (dUdr/r)*rij;
            if (currentParticleIndex == index_j) f = -f;
            return f;
        }
    };

    using Quartic = Bond2_<Quartic_>;

}}}}

/*@uammd-schema
type: [Bond2, Quartic]
inherits: Bond2
description: >-
  Anharmonic bond between two particles: a harmonic term plus a quartic
  stiffening term. All constants are given per bond.
latex: 'U = \frac{1}{2}K_2(r-r_0)^2 + \frac{1}{4}K_4(r-r_0)^4'
data:
  K2: {type: real, units: 'energy/distance^2', doc: Harmonic constant}
  K4: {type: real, units: 'energy/distance^4', doc: Quartic constant}
  r0: {type: real, units: distance, doc: Equilibrium distance}
@*/
REGISTER_BOND_INTERACTOR(
    Bond2,Quartic,
    uammd::structured::Interactor::BondsInteractor<uammd::structured::Potentials::Bond2::Quartic>
)
