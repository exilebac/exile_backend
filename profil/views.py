from rest_framework import viewsets, permissions, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from django.utils import timezone
from .models import Profil, Skill
from .serializers import ProfilSerializer, SkillSerializer

class SkillViewSet(viewsets.ModelViewSet):
    serializer_class = SkillSerializer
    permission_classes = [permissions.IsAuthenticated]
    
    def get_queryset(self):
        return Skill.objects.filter(profile__user=self.request.user)
    
    def perform_create(self, serializer):
        # Récupérer ou créer le profil de l'utilisateur
        profile, created = Profil.objects.get_or_create(user=self.request.user)
        serializer.save(profile=profile)

class ProfilViewSet(viewsets.ModelViewSet):
    serializer_class = ProfilSerializer
    queryset = Profil.objects.select_related('user').prefetch_related('skills').all()
    permission_classes = [permissions.AllowAny]  # Changed to allow public viewing
    filter_backends = [filters.SearchFilter]
    search_fields = ['user__username', 'user__full_name', 'user__profession', 'user__speciality', 'user__country', 'user__city', 'bio', 'location']

    def get_queryset(self):
        queryset = super().get_queryset()
        user_id = self.request.query_params.get('user')
        if user_id:
            queryset = queryset.filter(user_id=user_id)
        return queryset

    def get_permissions(self):
        if self.action in ['update', 'partial_update', 'destroy']:
            return [permissions.IsAuthenticated()]
        return [permissions.AllowAny()]

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)
        # Synchroniser la profession depuis CustomUser vers Profil lors de la création
        if self.request.user.profession:
            serializer.instance.profession = self.request.user.profession
            serializer.instance.save()

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        
        # Vérifier que l'utilisateur a le droit de modifier ce profil
        if instance.user != request.user:
            return Response({'detail': 'Permission denied'}, status=403)
        
        # Gérer l'upload de fichiers vers Supabase AVANT toute autre opération
        photo_file = request.FILES.get('photo')
        banner_file = request.FILES.get('banner')
        
        print(f'Files in request.FILES: {list(request.FILES.keys())}')
        print(f'Photo file: {photo_file}')
        print(f'Banner file: {banner_file}')
        
        if photo_file:
            from API.services.supabase_service import upload_file
            photo_filename = f"profile_{request.user.id}_{photo_file.name}"
            print(f'Uploading photo: {photo_filename}')
            upload_result = upload_file(photo_file, photo_filename)
            print(f'Photo upload result: {upload_result}')
            instance.photo = upload_result["filename"]
        
        if banner_file:
            from API.services.supabase_service import upload_file
            banner_filename = f"banner_{request.user.id}_{banner_file.name}"
            print(f'Uploading banner: {banner_filename}')
            upload_result = upload_file(banner_file, banner_filename)
            print(f'Banner upload result: {upload_result}')
            instance.banner = upload_result["filename"]
        
        # Supprimer les fichiers de request.FILES pour éviter pickle error
        if 'photo' in request.FILES:
            del request.FILES['photo']
        if 'banner' in request.FILES:
            del request.FILES['banner']
        
        # Synchroniser la profession entre CustomUser et Profil
        if 'profession' in request.data:
            profession = request.data['profession']
            # Mettre à jour CustomUser avec restriction de 30 jours
            if hasattr(request.user, 'can_update_profession') and request.user.can_update_profession():
                request.user.profession = profession
                request.user.last_profession_update = timezone.now()
                request.user.save()
            # Mettre à jour Profil (sans restriction)
            instance.profession = profession
        
        # Créer une copie de request.data sans les fichiers
        from django.http import QueryDict
        data_copy = QueryDict(mutable=True)
        for key, value in request.data.items():
            if key not in ['photo', 'banner']:
                data_copy[key] = value
        
        # Mettre à jour les autres champs (sans les fichiers)
        serializer = self.get_serializer(instance, data=data_copy, partial=partial, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        
        # Sauvegarder le profil avec les noms de fichiers Supabase
        instance.save()
        print(f'Profile saved with photo: {instance.photo}, banner: {instance.banner}')
        
        # Sérialiser l'instance mise à jour pour la réponse
        response_serializer = self.get_serializer(instance, context={'request': request})
        response_data = response_serializer.data
        print(f'Response data: {response_data}')
        return Response(response_data)
